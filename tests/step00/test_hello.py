# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMPの中で動くテスト（ステップ0-3のHelloプラグイン）
# run_batch_test.py から、GIMPのバッチモードに渡されます。
import os
from gi.repository import Gimp, Gio

proc = Gimp.get_pdb().lookup_procedure("plug-in-gpm-hello")
assert proc is not None, "プラグインが登録されていません"

img = Gimp.Image.new(480, 160, Gimp.ImageBaseType.RGB)
bg = Gimp.Layer.new(img, "背景", 480, 160, Gimp.ImageType.RGB_IMAGE, 100,
                    Gimp.LayerMode.NORMAL)
img.insert_layer(bg, None, 0)
bg.fill(Gimp.FillType.WHITE)

cfg = proc.create_config()
cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
cfg.set_property("image", img)
cfg.set_property("text", "  こんにちは\x07GIMP  " + "あ" * 500)
result = proc.run(cfg)
assert result.index(0) == Gimp.PDBStatusType.SUCCESS, "実行に失敗しました"

top = img.get_layers()[0]
assert top.get_name() == "Hello", "文字レイヤーの名前が違います"
text = top.get_text()
assert "\x07" not in text, "制御文字が残っています"
assert len(text) <= 100, "文字数の上限が効いていません"
print("文字:", text[:20], "... 長さ", len(text))

out_dir = os.environ.get("GPM_TEST_OUT")
if out_dir:
    path = os.path.join(out_dir, "hello.png")
    img.flatten()
    Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(path), None)
    print("書き出し:", path, os.path.getsize(path), "bytes")
img.delete()
print("GPM-TEST-OK")
