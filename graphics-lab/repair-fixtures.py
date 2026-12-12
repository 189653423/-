#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Repair pre-occupancy test fixtures. No production shader/runtime changes.

Patch 0028 reserves descriptor index zero for nil. These older interpreter
fixtures bind a live image to that index. Move the image AND its pushed ID to
index one; keep a neutral index-zero image, as the real descriptor heap does.
Keep all numerical result assertions, nil/freed-slot tests and scheduling checks.
"""
from pathlib import Path
import sys
root=Path(sys.argv[1])/"crates/metal2vulkan/src/tests"

def edit(file, pairs):
    p=root/file
    s=p.read_text()
    for before,after in pairs:
        if s.count(before)!=1:
            raise RuntimeError(f"{file}: missing/ambiguous anchor {before[:120]}")
        s=s.replace(before,after)
    p.write_text(s)

edit("engine_texture_oob.rs",[
    ("identity_harness::resource_id(0, word)", "identity_harness::resource_id(1, word)"),
    ("PushField::TextureLevelBase(TEXTURE) => push[o..o + 4].fill(0),",
     "PushField::TextureLevelBase(TEXTURE) => push[o..o + 4].copy_from_slice(&1u32.to_le_bytes()),"),
    ("""    let Some(n) = views else {
        return vec![identity_harness::texture(plan, 0, 0, image.clone())];
    };
    let slot = identity_harness::texture_slot(plan, 0);
    (0..n)""",
     """    let slot = identity_harness::texture_slot(plan, 0);
    let nil = Image::new(slot, [1, 1, 1], 1, 1, 1);
    let Some(n) = views else {
        return vec![nil, identity_harness::texture(plan, 0, 1, image.clone())];
    };
    std::iter::once(nil).chain((0..n)"""),
    (".at_element(e);", ".at_element(e + 1);"),
    ("""            view
        })
        .collect()""",
     """            view
        }))
        .collect()"""),
    ("outs.push((o.buffers, imgs.remove(0)));", "outs.push((o.buffers, imgs.remove(1)));"),
])
edit("engine_texture_oob/through.rs",[
    ("identity_harness::resource_id(0, texture)", "identity_harness::resource_id(1, texture)"),
])
edit("engine_half_moves.rs",[
    ("let mut img = Image::new(slot, [WIDTH, HEIGHT, 1], 1, 1, 1);",
     "let mut img = Image::new(slot, [WIDTH, HEIGHT, 1], 1, 1, 1).at_element(1);"),
    ("identity_harness::resource_id(0, word)", "identity_harness::resource_id(1, word)"),
    ("resources(&c.plan, &ids), vec![img])",
     "resources(&c.plan, &ids), vec![Image::new(slot, [1, 1, 1], 1, 1, 1), img])"),
    ("let at = imgs[0].index(", "let at = imgs[1].index("),
    ("let t = imgs[0].texels[at][lane];", "let t = imgs[1].texels[at][lane];"),
])
edit("engine_metal_readings.rs",[
    ("identity_harness::resource_id(0, word)", "identity_harness::resource_id(1, word)"),
    ("vec![image.clone()]", "vec![Image::new(image.slot, [1, 1, 1], 1, 1, 1), image.clone().at_element(1)]"),
    ("resource ID naming element 0", "resource ID naming element 1"),
])
edit("engine_sampler_tail.rs",[
    ("identity_harness::resource_id(0, identity_harness::word(PixelFormat::RGBA32Float))",
     "identity_harness::resource_id(1, identity_harness::word(PixelFormat::RGBA32Float))"),
    ("vec![t.clone()]", "vec![Image::new(t.slot, [1, 1, 1], 1, 1, 1), t.clone().at_element(1)]"),
])
edit("engine_sampler.rs",[
    ("assert_eq!(count(&a, OP_SELECTION_MERGE), 0, \"{stem}\");",
     """// One occupancy guard is required on a profile without native null descriptors.
        let guard = usize::from(!p.fields().descriptors.null_descriptor);
        assert_eq!(count(&a, OP_SELECTION_MERGE), guard, "{stem}");"""),
    ("assert_eq!(count(&a, OP_PHI), 0, \"{stem}\");",
     "assert_eq!(count(&a, OP_PHI), guard, \"{stem}\");"),
    ("is one sample instruction and no branch on", "is one sample instruction and at most one occupancy branch on"),
])
# The broad blend test isolates image support; the later dedicated test already
# verifies that missing dualSrcBlend is a typed refusal (patch 0034).
edit("engine_extended_range/blended_pipelines.rs",[
    ("""for stem in VENUES.into_iter().chain(["runtime-floor"]) {
        let dev = device(stem);""",
     """for stem in VENUES.into_iter().chain(["runtime-floor"]) {
        let dev = if stem == "runtime-floor" {
            let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("../metal2vulkan-validation/profiles/runtime-floor.json");
            let text = std::fs::read_to_string(path).expect("profile");
            let mut desc = DeviceDescription::from_khronos_json(&text, None).expect("description");
            desc.features.insert(crate::device::requirements::VkFeature::DualSrcBlend);
            desc.limits.max_fragment_dual_src_attachments = 1;
            Device::from_queries(desc).expect("device")
        } else {
            device(stem)
        };"""),
])
print("Updated seven stale test fixtures; production files untouched")
