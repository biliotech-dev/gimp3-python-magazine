# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""GIMP の中でだけ動く部分（core.export の GIMP 側）。

- 開く前に大きさを確かめてから開く（T03）
- 書き出すときは、メタデータ（撮影場所・カメラ・日時など）を既定で入れない（T09）
- 保存先は export.reserve_output() で予約したパスだけを使う（T04・T05）
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Tuple

import gi
gi.require_version("Gimp", "3.0")
gi.require_version("Gegl", "0.4")
from gi.repository import Gegl, Gimp, Gio  # noqa: E402

from .imageinfo import ImageInfo, read_image_info  # noqa: E402
from .metatags import has_gps  # noqa: E402
from .safety import MAX_PIXELS, MAX_SIDE, check_image_size  # noqa: E402

EXPORT_PROCS = {"jpeg": "file-jpeg-export", "png": "file-png-export",
                "webp": "file-webp-export", "psd": "file-psd-export"}
_METADATA_SWITCHES = ("include-exif", "include-iptc", "include-xmp",
                      "include-thumbnail", "include-comment")


class ImageLoadError(RuntimeError):
    pass


class ExportError(RuntimeError):
    pass


def gfile_to_path(f) -> Optional[Path]:
    """GIMP から渡されたファイル（Gio.File）を Path にする。選ばれていなければ None。"""
    if f is None:
        return None
    p = f.get_path()
    return Path(p) if p else None


def open_checked(path, max_pixels: int = MAX_PIXELS,
                 max_side: int = MAX_SIDE) -> Tuple["Gimp.Image", ImageInfo]:
    """先頭を読んで大きさを確かめてから、GIMP で開く。"""
    info = read_image_info(path)                       # 形式が分からなければここで止まる
    check_image_size(info.width, info.height, max_pixels, max_side)
    try:
        img = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(path)))
    except Exception as e:  # GLib.Error など
        raise ImageLoadError(f"開けませんでした: {e}") from None
    if img is None:
        raise ImageLoadError("開けませんでした")
    try:
        check_image_size(img.get_width(), img.get_height(), max_pixels, max_side)
    except Exception:
        img.delete()
        raise
    return img, info


def apply_orientation(img) -> bool:
    """EXIF の「向き」の情報どおりに、画素そのものを回す。回したら True。

    GIMP 3.2.8 は、画面なしで開くと向きの情報を使わない（3.2.8 / Linux で確認）。
    このままメタデータを消すと、写真が横倒しのまま保存されてしまう。
    """
    md = img.get_metadata()
    if md is None:
        return False
    try:
        o = int(md.get_orientation())
    except Exception:
        return False
    R, F = Gimp.RotationType, Gimp.OrientationType
    steps = {2: [F.HORIZONTAL], 3: [R.DEGREES180], 4: [F.VERTICAL],
             5: [R.DEGREES90, F.HORIZONTAL], 6: [R.DEGREES90],
             7: [R.DEGREES90, F.VERTICAL], 8: [R.DEGREES270]}.get(o)
    if not steps:
        return False
    for step in steps:
        if isinstance(step, Gimp.RotationType):
            img.rotate(step)
        else:
            img.flip(step)
    try:
        md.set_orientation(1)       # 回したので「向きの情報」は「そのまま」にする
        img.set_metadata(md)
    except Exception:
        pass
    return True


def to_rgb(img) -> None:
    if img.get_base_type() != Gimp.ImageBaseType.RGB:
        img.convert_rgb()


def flatten_onto(img, color: str = "#FFFFFF") -> None:
    """背景の色を決めてから1枚にまとめる（透明な部分はその色になる）。"""
    Gimp.context_push()
    try:
        Gimp.context_set_background(Gegl.Color.new(color))
        img.flatten()
    finally:
        Gimp.context_pop()


def merge_layers(img) -> None:
    if len(img.get_layers()) > 1:
        img.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)


def scale_to(img, width: int, height: int) -> None:
    if (width, height) == (img.get_width(), img.get_height()):
        return
    Gimp.context_push()
    try:
        Gimp.context_set_interpolation(Gimp.InterpolationType.LOHALO)
        img.scale(width, height)
    finally:
        Gimp.context_pop()


def pad_to(img, box_width: int, box_height: int, color: str = "#FFFFFF") -> None:
    """キャンバスを box の大きさに広げ、真ん中に置いて、まわりを color で埋める。"""
    w, h = img.get_width(), img.get_height()
    img.resize(box_width, box_height, (box_width - w) // 2, (box_height - h) // 2)
    for layer in img.get_layers():
        layer.resize_to_image_size()
    flatten_onto(img, color)


def strip_metadata(img) -> None:
    """画像についている EXIF・XMP・IPTC とコメントを、画像から取り除く。"""
    img.set_metadata(Gimp.Metadata.new())
    if "gimp-comment" in img.get_parasite_list():
        img.detach_parasite("gimp-comment")


def export_image(img, path, fmt: str, quality: int = 85,
                 keep_color_profile: bool = True) -> None:
    """メタデータを入れずに書き出す。path は reserve_output() で予約したもの。"""
    if fmt not in EXPORT_PROCS:
        raise ExportError(f"対応していない形式です: {fmt}")
    proc = Gimp.get_pdb().lookup_procedure(EXPORT_PROCS[fmt])
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", img)
    cfg.set_property("file", Gio.File.new_for_path(str(path)))
    for key in _METADATA_SWITCHES:
        if cfg.find_property(key) is not None:
            cfg.set_property(key, False)
    if cfg.find_property("include-color-profile") is not None:
        cfg.set_property("include-color-profile", keep_color_profile)
    if fmt == "jpeg":
        # JPEG の品質は GIMP 独自の目盛り（公式マニュアル）。ほかのソフトの同じ数字とは限らない
        cfg.set_property("quality", max(1, min(100, quality)) / 100.0)
    elif fmt == "webp":
        cfg.set_property("quality", float(max(1, min(100, quality))))
    result = proc.run(cfg)
    if result.index(0) != Gimp.PDBStatusType.SUCCESS:
        raise ExportError(f"書き出しに失敗しました: {path.name if hasattr(path, 'name') else path}")


PREF_NAMES = {"exif": "Exif", "xmp": "XMP", "iptc": "IPTC", "thumbnail": "サムネイル", "comment": "コメント"}


def export_prefs() -> Dict[str, bool]:
    """GIMP の環境設定の「メタデータを書き出す」の値（Gimp.export_exif() など）。"""
    return {k: bool(getattr(Gimp, f"export_{k}")()) for k in PREF_NAMES}


def export_jpeg_clean(img, path, quality: int = 85, keep_color_profile: bool = True) -> None:
    """JPEG を、環境設定にかかわらず、Exif・XMP・IPTC・サムネイル・コメントを入れずに書き出す。

    5 つの切りかえを、書き出しの呼び出しのたびに False にする。どれか 1 つでも切りかえが見つからなければ、
    書き出さずに止める（GIMP の版が変わって名前が変わったときに、黙って入れてしまわないため）。
    """
    proc = Gimp.get_pdb().lookup_procedure(EXPORT_PROCS["jpeg"])
    cfg = proc.create_config()
    missing = [k for k in _METADATA_SWITCHES if cfg.find_property(k) is None]
    if missing:
        raise ExportError("メタデータの切りかえが見つからないので、書き出しません: " + "・".join(missing))
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", img)
    cfg.set_property("file", Gio.File.new_for_path(str(path)))
    for key in _METADATA_SWITCHES:
        cfg.set_property(key, False)
    if cfg.find_property("include-color-profile") is not None:   # 色の情報は個人の情報ではないので、前のとおり残す
        cfg.set_property("include-color-profile", keep_color_profile)
    cfg.set_property("quality", max(1, min(100, quality)) / 100.0)
    result = proc.run(cfg)
    if result.index(0) != Gimp.PDBStatusType.SUCCESS:
        raise ExportError(f"書き出しに失敗しました: {Path(path).name}")


def metadata_summary(img) -> Dict[str, bool]:
    """画像に、どんな個人の情報が入っているかを「ある・ない」だけで返す。

    値そのもの（緯度・経度など）は返さない。結果の一覧に写さないため。
    """
    md = img.get_metadata()
    exif = list(md.get_exif_tags()) if md else []
    xmp = list(md.get_xmp_tags()) if md else []
    iptc = list(md.get_iptc_tags()) if md else []
    try:
        comment = bool(md.get_comment()) if md else False
    except Exception:
        comment = False
    comment = comment or "gimp-comment" in img.get_parasite_list()
    return {
        # GPS の欄（緯度・経度・高度・時刻など）に1つでもあれば「あり」
        "gps": has_gps(exif, xmp),
        "location_text": any(k in t for t in iptc + xmp
                             for k in ("City", "Location", "ProvinceState", "Country")),
        "camera": any(t in exif for t in ("Exif.Image.Make", "Exif.Image.Model",
                                          "Exif.Photo.LensModel")),
        "owner_serial": any(t in exif for t in ("Exif.Photo.CameraOwnerName",
                                                "Exif.Photo.BodySerialNumber",
                                                "Exif.Image.Artist")),
        "datetime": any(t in exif for t in ("Exif.Photo.DateTimeOriginal",
                                            "Exif.Image.DateTime",
                                            "Exif.Photo.DateTimeDigitized")),
        "thumbnail": any(t.startswith("Exif.Thumbnail.") for t in exif),
        "exif": bool(exif),
        "xmp": bool(xmp),
        "iptc": bool(iptc),
        "comment": comment,
    }


def progress(i: int, total: int, text: str) -> None:
    Gimp.progress_set_text(text)
    Gimp.progress_update(i / max(total, 1))


def short_error(e: Exception) -> str:
    text = str(e) or e.__class__.__name__
    return text.replace("\n", " ")[:200]


def run_each(files, work, label: str):
    """1ファイルずつ work(src) を動かす。1つ失敗しても、残りは続ける。

    work は、結果の一覧に足す値のリストを返す。戻り値は結果の行のリスト。
    """
    rows = []
    total = len(files)
    for i, src in enumerate(files):
        progress(i, total, f"{label} {i + 1}/{total}: {src.name}")
        try:
            rows.append([src.name, "OK", *work(src)])
        except Exception as e:  # 1枚の失敗で全体を止めない
            rows.append([src.name, "NG", short_error(e)])
    progress(total, total, f"{label} 完了")
    return rows


def show_dialog(procedure, config, title: str, fields, binary: str, note: Optional[str] = None) -> bool:
    """引数から設定の画面を作って見せる。OK なら True。note があれば、いちばん上に文として出す。"""
    gi.require_version("GimpUi", "3.0")
    from gi.repository import GimpUi
    GimpUi.init(binary)
    dialog = GimpUi.ProcedureDialog.new(procedure, config, title)
    fields = list(fields)
    if note:
        dialog.get_label("gpm-note", note, False, False)
        fields.insert(0, "gpm-note")
    dialog.fill(fields)
    ok = dialog.run()
    dialog.destroy()
    return bool(ok)


# ---- ステップ1-6〜1-8：開いている画像から書き出す -------------------------

def source_path(img) -> Optional[Path]:
    """画像の元のファイル（XCF か、読みこんだ PNG・JPEG など）。まだ保存していなければ None。"""
    f = img.get_file()
    p = f.get_path() if f is not None else None
    return Path(p) if p else None


def visible_copy(img, fmt: str):
    """見えている状態を1枚にまとめた「コピー」を作る。元の画像は変えない。

    コピーは、使い終わったら呼んだ側で delete() する。
    """
    check_image_size(img.get_width(), img.get_height())
    if not any(l.get_visible() for l in img.get_layers()):
        raise ValueError("見えているレイヤーがありません")
    dup = img.duplicate()
    try:
        to_rgb(dup)
        if fmt == "jpeg":
            flatten_onto(dup, "#FFFFFF")      # JPEG は透明を持てないので白にする
        else:
            dup.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
        strip_metadata(dup)
    except Exception:
        dup.delete()
        raise
    return dup


def _is_shown(layer) -> bool:
    """自分と、外側のグループがすべて「見える」なら True。"""
    item = layer
    while item is not None:
        if not item.get_visible():
            return False
        item = item.get_parent()
    return True


def walk_layers(img, unit: str = "top", visible_only: bool = True):
    """書き出す単位のレイヤーを、上から順に (表示名, レイヤー) で返す。

    unit="top"  : 一番上の階層ごと。グループは中身ごと1枚にする
    unit="leaf" : グループの中まで入り、ふつうのレイヤーを1枚ずつ（表示名は「グループ-レイヤー」）
    """
    out = []

    def visit(layers, prefix):
        for layer in layers:
            if visible_only and not _is_shown(layer):
                continue
            label = f"{prefix}{layer.get_name()}"
            if unit == "leaf" and layer.is_group():
                visit(layer.get_children(), label + "-")
            else:
                out.append((label, layer))

    visit(img.get_layers(), "")
    return out


def layer_to_image(src_img, layer, fit: str = "layer"):
    """1枚のレイヤー（グループも可）だけを、新しい画像にコピーする。元の画像は変えない。

    fit="layer"  : レイヤーの大きさで切り抜く（キャンバスの外は捨てる）
    fit="canvas" : キャンバスの大きさのまま、同じ位置に置く
    戻り値の画像は、使い終わったら呼んだ側で delete() する。中身がなければ None。
    """
    from .layout import clip_box
    cw, ch = src_img.get_width(), src_img.get_height()
    ok, x, y = layer.get_offsets()
    box = clip_box(x, y, layer.get_width(), layer.get_height(), cw, ch)
    if box is None:
        return None
    if fit == "canvas":
        box = (0, 0, cw, ch)
    bx, by, bw, bh = box
    check_image_size(bw, bh)
    new = Gimp.Image.new_with_precision(bw, bh, Gimp.ImageBaseType.RGB, src_img.get_precision())
    try:
        copy = Gimp.Layer.new_from_drawable(layer, new)
        new.insert_layer(copy, None, 0)
        copy.set_visible(True)
        copy.set_offsets(x - bx, y - by)
        new.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
        strip_metadata(new)
    except Exception:
        new.delete()
        raise
    return new


# ---- ステップ1-9・1-10：SNS 向け ---------------------------------------------

def orientation_tag(img) -> int:
    """EXIF の「向き」の値（1 ならそのまま）。読めなければ 1。"""
    md = img.get_metadata()
    if md is None:
        return 1
    try:
        return int(md.get_orientation())
    except Exception:
        return 1


def fix_orientation_in_place(img) -> bool:
    """開いている画像を、向きの情報どおりに回す（元に戻すの1回分にまとめる）。回したら True。"""
    if orientation_tag(img) in (0, 1):
        return False
    img.undo_group_start()
    try:
        return apply_orientation(img)
    finally:
        img.undo_group_end()


def walk_all_layers(img):
    """すべてのレイヤーを、上から順に (レイヤー, 見えているか) で返す（グループの中も）。"""
    out = []

    def visit(layers, parent_shown):
        for layer in layers:
            shown = parent_shown and layer.get_visible()
            out.append((layer, shown))
            if layer.is_group():
                visit(layer.get_children(), shown)

    visit(img.get_layers(), True)
    return out


def content_bounds(img, layer):
    """レイヤーの、色のついた（透明でない）部分の範囲 (x, y, w, h)。キャンバスの中だけ。

    選択範囲を使うので、開いている画像ではなく、複製した画像に対して呼ぶこと。
    中身がなければ None。
    """
    img.select_item(Gimp.ChannelOps.REPLACE, layer)
    try:
        ok, non_empty, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
    finally:
        Gimp.Selection.none(img)
    if not non_empty:
        return None
    return x1, y1, x2 - x1, y2 - y1


def add_rect_layer(img, parent, name: str, x: int, y: int, w: int, h: int,
                   color: str, opacity: float = 100.0, position: int = 0):
    """色で塗った四角のレイヤーを足す。選択範囲は使わない（作業中の選択を壊さない）。"""
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, opacity,
                           Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, parent, position)
    layer.set_offsets(x, y)
    Gimp.context_push()
    try:
        Gimp.context_set_foreground(Gegl.Color.new(color))
        layer.fill(Gimp.FillType.FOREGROUND)
    finally:
        Gimp.context_pop()
    return layer


# ---- ステップ1-13・1-14：印刷用 ----------------------------------------------

def export_pdf(img, path) -> None:
    """1ページの PDF に書き出す。path は reserve_output() で予約したもの。

    ページの大きさは「画像の px ÷ 解像度」で決まる（3.2.8 / Linux で確認）。
    見えないレイヤーは入れない。PDF には、作ったソフト（cairo）と作った日時が入る。
    """
    proc = Gimp.get_pdb().lookup_procedure("file-pdf-export")
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", img)
    cfg.set_property("file", Gio.File.new_for_path(str(path)))
    cfg.set_property("ignore-hidden", True)
    cfg.set_property("layers-as-pages", False)
    result = proc.run(cfg)
    if result.index(0) != Gimp.PDBStatusType.SUCCESS:
        raise ExportError(f"書き出しに失敗しました: {path.name if hasattr(path, 'name') else path}")


def page_mm(img) -> Tuple[float, float]:
    """画像を印刷したときの大きさ（mm）。画像の px と解像度から計算する。"""
    ok, xres, yres = img.get_resolution()
    return img.get_width() / xres * 25.4, img.get_height() / yres * 25.4


# ---- ステップ3-1・3-2：フィルターの手順（アクション）をかける ---------------------

FILTER_GTYPES = {"gdouble": "double", "gint": "int", "guint": "uint", "gboolean": "boolean", "GeglColor": "color"}


def filter_pspecs(name: str):
    """フィルターの設定の説明（名前・型・範囲・選択肢）を、GIMP に聞いて返す（action.plan に渡す形）。"""
    va = Gimp.DrawableFilter.operation_get_pspecs(name)
    out = []
    for p in (va.index(i) for i in range(va.length())):
        gtype = p.value_type.name
        d = {"name": p.name, "gtype": gtype, "type": FILTER_GTYPES.get(gtype, "other")}
        if type(p).__name__ == "ParamChoice":
            d["type"] = "choice"
            d["choices"] = list(Gimp.param_spec_choice_get_choice(p).list_nicks())
        elif d["type"] in ("double", "int", "uint"):
            d["min"], d["max"] = p.minimum, p.maximum
        out.append(d)
    return out


def make_color(hex8: str):
    """#RRGGBBAA（sRGB）から Gegl.Color を作る。"""
    c = Gegl.Color.new(hex8[:7])
    r, g, b, _ = c.get_rgba()
    c.set_rgba(r, g, b, int(hex8[7:9], 16) / 255)
    return c


def _same(kind: str, want, got) -> bool:
    from .action import color_hex
    if kind == "color":
        return color_hex(got.get_rgba()) == want
    if kind == "double":
        return abs(float(got) - want) < 1e-6
    return got == want


def apply_filter_steps(layer, steps, mode: str = "merge") -> None:
    """action.plan で確かめた手順を、かけた順にかける。設定を読み戻して、違えば止める。"""
    if mode not in ("merge", "append"):
        raise ValueError("かけかたは merge か append です")
    for i, s in enumerate(steps, 1):
        f = Gimp.DrawableFilter.new(layer, s["op"], s["title"])
        cfg = f.get_config()
        for k, kind, v in s["values"]:
            cfg.set_property(k, make_color(v) if kind == "color" else v)
        bad = [k for k, kind, v in s["values"] if not _same(kind, v, cfg.get_property(k))]
        if bad:
            raise ValueError(f"{i} 番目の手順で、読み戻した設定が違いました：{'・'.join(bad)}")
        f.set_opacity(s["opacity"])
        f.update()
        if mode == "merge":
            layer.merge_filter(f)
        else:
            layer.append_filter(f)
