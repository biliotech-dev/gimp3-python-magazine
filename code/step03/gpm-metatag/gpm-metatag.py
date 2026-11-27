#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-46：写真のメタデータ（作者・著作権・説明・キーワード）を、フォルダごと書き足す

すること
- フォルダの JPEG に、作者・著作権・説明・キーワードを書いたコピーを、別のフォルダに作る
- 同じ中身を XMP と IPTC の両方に書く。キーワードと作者は「複数の値」として、前の値を消してから 1 つずつ書く
- Exif の作者・著作権・説明は ASCII の欄。ASCII でない値のときは、前の Exif の値を消す（一覧に「消す項目」と出す）
- キーワードは「いまのキーワードに足す」「入れかえる」「キーワードを全部消す」から選ぶ。空で「入れかえる」は断る
- 「入れかえる」「全部消す」では、Windows のキーワード（XPKeywords）・作者（XPAuthor）と、Lightroom の階層の
  キーワード（lr:hierarchicalSubject）も消す。「足す」では「残る項目」として一覧に出す
- UTF-8 の印のない古い IPTC は、UTF-8 として読めれば UTF-8、読めなければ Latin-1（Windows-1252）として読み、
  UTF-8 で書き直す（どちらで読んだかを一覧に出す）
- Photoshop の IPTC の印（APP13 の 0x0425、IPTC の MD5）があれば、新しい IPTC の MD5 に書き直す。書き直すと危ない
  とき（IPTC がない・2 つある）は印を外す
- 最初は「見るだけ」：何も書かずに、1 枚ずつの予定を返す
- 位置情報（Exif の GPS・XMP の GPS・Exif のサムネイル・XMP の見本の画像・Photoshop の見本の画像）は、最初は消す

セキュリティと決まり
- 元のファイルは変えない。自分だけのフォルダ（0700）の中で書いて確かめてから、保存先に O_CREAT|O_EXCL|O_NOFOLLOW で
  新しいファイルを作り、その記述子にそのまま書く。名前で開き直さない。書いたあとで入れかわっていたら止める（T05・T04）
- 保存先は入力の外だけ。入れ子もリンクも断る。保存先のフォルダの直下にだけ作る（T04）
- 画像は開かない（画素を書き直さない）。画素のデータ（SOS から最後まで）が元と同じかを確かめる（T05）
- 1 回 500 ファイル・1 ファイル 50MB まで。文字は長さ・見えない文字・IPTC のバイト数の上限で止める。読めない欄は黙って
  捨てずに、ファイルの名前つきで止める（T03）
- 書いたあとで位置情報と見本の画像を探し、消す設定なのに残っていれば止める（T09）
- ネットにつながない。外部コマンドを呼ばない
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, Gio, GLib, GObject

from gpm_core import batch, gimp_io, location, metaedit as M
from gpm_core.metatags import has_gps

PLUG_IN_PROC = "plug-in-gpm-metatag"
PLUG_IN_BINARY = "gpm-metatag"


def read_limited(path: Path) -> bytes:
    """リンクをたどらずに、上限までだけ読む。"""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as f:
        data = f.read(M.MAX_FILE_BYTES + 1)
    if len(data) > M.MAX_FILE_BYTES:
        raise M.MetaEditError("大きすぎます")
    return data


def load_md(path: Path):
    md = Gimp.Metadata.load_from_file(Gio.File.new_for_path(str(path)))
    if md is None:
        raise M.MetaEditError("メタデータを読めませんでした")
    return md


def multi(md, tag):
    """並びの欄の値。読めないときは黙って [] にせず、止める。"""
    if not md.try_has_tag(tag):
        return []
    try:
        return list(md.try_get_tag_multiple(tag) or [])
    except Exception as e:
        raise M.MetaEditError(f"{tag} を読めませんでした（{gimp_io.short_error(e)}）") from None


def xmp_thumbs(xmp):
    return [t for t in xmp if t.startswith("Xmp.xmp.Thumbnails")]


class Job:
    """1 枚分の予定（見るだけでも、書くときでも同じものを使う）。"""

    def __init__(self, src: Path, fields, new_kw, kw_mode, gps_mode):
        self.src, self.gps_mode = src, gps_mode
        self.data = read_limited(src)
        self.pixels = M.image_part(self.data)
        self.iptc = M.read_iptc(self.data)                  # 印のない古い IPTC は Latin-1 として読む
        md = load_md(src)
        exif, xmp, iptc = list(md.get_exif_tags()), list(md.get_xmp_tags()), list(md.get_iptc_tags())
        self.old_kw = M.keywords_of(multi(md, M.KW_XMP), self.iptc.values.get(M.KW_IPTC, []))
        self.kw = M.merge_keywords(self.old_kw, new_kw, kw_mode)
        self.plan = M.plan_tags(fields, self.kw, kw_mode)
        self.legacy = []
        if "Iptc.Envelope.CharacterSet" in self.plan.strings:
            for tag in self.iptc.legacy:                    # UTF-8 の印の下に、Latin-1 のバイトを残さない
                self.legacy.append(tag.split(".")[-1])
                if tag not in self.plan.lists and tag not in self.plan.strings:
                    self.plan.lists[tag] = self.iptc.values[tag]
        self.gps = has_gps(exif, xmp)
        self.place = any(k in t for t in iptc + xmp for k in ("City", "ProvinceState", "Country"))
        removed, left = M.removed_and_left(self.plan, exif + xmp, kw_mode)
        self.thumbs = xmp_thumbs(xmp) if gps_mode == "remove" else []
        self.previews = sorted(set(M.IRB_PREVIEWS) & M.irb_ids(self.data)) if gps_mode == "remove" else []
        removed += (["XMP の見本の画像"] if self.thumbs else []) + [M.IRB_PREVIEWS[i] for i in self.previews]
        notes = []
        if self.legacy:
            notes.append(f"IPTC に UTF-8 の印がなく、UTF-8 として読めない値を Latin-1 として読み、UTF-8 で書き直す（{'・'.join(self.legacy)}）")
        self.has_digest = M.iptc_digest(self.data)[0] is not None
        if self.has_digest:
            notes.append("Photoshop の IPTC の印（0x0425）を、新しい IPTC に合わせて書き直す")
        guessed = [t.split(".")[-1] for t in self.iptc.guessed]
        if guessed:
            notes.append(f"IPTC に UTF-8 の印はないが、UTF-8 として読めた（{'・'.join(guessed)}）")
        self.line = M.describe(src.name, self.old_kw, self.kw, fields, self.gps, gps_mode, self.place,
                               kw_mode, removed, left, notes)
        self.fields = fields

    def apply(self, md) -> None:
        for tag in self.plan.clear + self.thumbs:
            md.try_clear_tag(tag)
        for tag, values in self.plan.lists.items():
            md.try_clear_tag(tag)
            if values:
                md.try_set_tag_multiple(tag, values)
        for tag, value in self.plan.strings.items():
            md.try_clear_tag(tag)
            md.try_set_tag_string(tag, value)
        if self.gps_mode == "remove":
            md.try_delete_gps_info()
            for t in list(md.get_xmp_tags()):
                if has_gps([], [t]):
                    md.try_clear_tag(t)
            md.try_clear_tag("Exif.Image.GPSTag")
            md.try_erase_exif_thumbnail()       # サムネイルの中に GPS が残っていることがある

    def build(self) -> bytes:
        """自分だけのフォルダ（0700）の中で書いて、確かめたバイト列を返す。保存先にはまだ何も作らない。"""
        work = Path(tempfile.mkdtemp(prefix="gpm-metatag-"))
        try:
            tmp = work / "work.jpg"
            tmp.write_bytes(self.data)
            md = load_md(tmp)
            self.apply(md)
            if not md.save_to_file(Gio.File.new_for_path(str(tmp))):
                raise M.MetaEditError("メタデータを書けませんでした")
            out = tmp.read_bytes()
            if self.previews:
                out, _ = M.strip_irb(out)
            out, self.digest = M.fix_iptc_digest(out)     # IPTC を変えたので、0x0425 の印を合わせる
            tmp.write_bytes(out)
            self.check(out, load_md(tmp))
            return out
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def check(self, out: bytes, md) -> None:
        if M.image_part(out) != self.pixels:
            raise M.MetaEditError("画素のデータが変わりました")
        ipt = M.read_iptc(out)
        if multi(md, M.KW_XMP) != self.kw or ipt.values.get(M.KW_IPTC, []) != self.kw:
            raise M.MetaEditError("書いたキーワードを読み返すと、ちがっていました")
        if "creator" in self.fields and ipt.values.get("Iptc.Application2.Byline") != [self.fields["creator"]]:
            raise M.MetaEditError("書いた作者を読み返すと、IPTC がちがっていました")
        if ipt.legacy and "Iptc.Envelope.CharacterSet" in self.plan.strings:
            raise M.MetaEditError("UTF-8 の印の下に、Latin-1 の値が残りました")
        stored, current = M.iptc_digest(out)
        if stored is not None and stored != current:
            raise M.MetaEditError("Photoshop の IPTC の印（0x0425）が、新しい IPTC と合っていません")
        left = [t for t in self.plan.clear + self.thumbs if md.try_has_tag(t)]
        if left:
            raise M.MetaEditError("消すはずの項目が残りました：" + "・".join(left))
        if self.gps_mode == "remove":
            if {"exif", "xmp"} & location.find_in_bytes(out):
                raise M.MetaEditError("位置情報が残っています（読めない形の XMP など）")
            if set(M.IRB_PREVIEWS) & M.irb_ids(out):
                raise M.MetaEditError("Photoshop の見本の画像が残っています")


def run_metatag(src_dir, dst_dir, mode, creator, rights, description, keywords, kw_mode, gps_mode):
    if mode not in M.MODES or gps_mode not in M.GPS_MODES:
        raise M.MetaEditError("選び方がちがいます")
    fields = M.check_fields(creator, rights, description)
    new_kw = M.parse_keywords(keywords)
    M.check_keyword_mode(kw_mode, new_kw)                  # 書き方を先に確かめる（空で入れかえる、は断る）
    if not fields and not new_kw and kw_mode == "add" and gps_mode == "keep":
        raise M.MetaEditError("書くものがありません（作者・著作権・説明・キーワードのどれかを入れてください）")
    src, dst = batch.check_folders(src_dir, dst_dir)
    files, skipped = batch.walk_images(src, False, M.MAX_FILES, M.MAX_FILE_BYTES)
    todo = []
    for rel in files:
        if M.is_target(rel.name):
            todo.append(rel)
        else:
            skipped.append((rel.as_posix(), "JPEG ではないので飛ばしました"))
    jobs = []
    for i, rel in enumerate(todo):
        gimp_io.progress(i, len(todo), f"読む {i + 1}/{len(todo)}: {rel.name}")
        try:
            jobs.append(Job(src / rel, fields, new_kw, kw_mode, gps_mode))
        except Exception as e:
            raise M.MetaEditError(f"{rel.name} のメタデータを読めませんでした（{gimp_io.short_error(e)}）。"
                                  "1 つも書いていません") from None
    plan_lines = [j.line for j in jobs] + [f"{s}：{why}" for s, why in skipped]
    exif_note = M.plan_tags(fields, []).skipped_exif
    if mode == "preview":
        return 0, plan_lines, exif_note
    written = []
    for i, job in enumerate(jobs):
        gimp_io.progress(i, len(jobs), f"書く {i + 1}/{len(jobs)}: {job.src.name}")
        try:
            written.append(M.write_new_bytes(dst, job.src.name, job.build()))
        except Exception as e:
            raise M.MetaEditError(f"{job.src.name} で止めました（{gimp_io.short_error(e)}）。"
                                  f"書き終えたのは {len(written)} 個です。元のファイルは変えていません") from None
    gimp_io.progress(len(jobs), len(jobs), "完了")
    return len(written), plan_lines + [f"→ {p.name}" for p in written], exif_note


def run(procedure, config, data):
    names = ["input-folder", "output-folder", "mode", "creator", "rights", "description",
             "keywords", "keyword-mode", "location"]
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "メタデータの一括編集", names, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    mode = config.get_property("mode")
    try:
        count, plan, exif_note = run_metatag(
            gimp_io.gfile_to_path(config.get_property("input-folder")),
            gimp_io.gfile_to_path(config.get_property("output-folder")),
            mode, config.get_property("creator"), config.get_property("rights"),
            config.get_property("description"), config.get_property("keywords"),
            config.get_property("keyword-mode"), config.get_property("location"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    note = ("。" + "・".join(exif_note) + "は ASCII ではないので、Exif の欄には書かず、前の Exif の値を消します（XMP と IPTC には書きます）"
            if exif_note else "")
    if mode == "preview":
        Gimp.message(f"見るだけ（何も書いていません）：{len(plan)} 行の予定{note}")
    else:
        Gimp.message(f"メタデータの一括編集：{count} 個のコピーを書きました。元のファイルは変えていません{note}")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, count))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, plan))
    return rv


def choice(d):
    c = Gimp.Choice.new()
    for i, (k, label) in enumerate(d.items()):
        c.add(k, i, label, "")
    return c


class MetaTag(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("メタデータの一括編集（作者・キーワード）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("フォルダの JPEG に、作者・著作権・説明・キーワードを書いたコピーを作ります",
                                    "元のファイルは変えません。画素は書き直しません。最初は見るだけで、予定の一覧を返します。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode,
                                    Gimp.RunMode.NONINTERACTIVE, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("input-folder", "入力のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先のフォルダ（入力の外）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_choice_argument("mode", "すること", None, choice(M.MODES), "preview",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("creator", "作者（空ならいまのまま）", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("rights", "著作権（空ならいまのまま）", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("description", "説明（空ならいまのまま）", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("keywords", "キーワード（「、」か「,」で区切る）", None, "",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_choice_argument("keyword-mode", "キーワードの書き方", None, choice(M.KEYWORD_MODES), "add",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_choice_argument("location", "位置情報", None, choice(M.GPS_MODES), "remove",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("count", "書いたコピーの数（見るだけでは 0）", None, 0, GLib.MAXINT, 0,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("plan", "1 枚ずつの予定と、書いたファイルの名前", None,
                                                GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(MetaTag.__gtype__, sys.argv)
