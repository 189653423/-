#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later OR LGPL-3.0-or-later
"""Move iDroid's driver selection and diagnostic input to the consumer boundary.

The pinned runtime still executes its existing workarounds. The adapter supplies
the same driver facts it used previously; the coherence, architecture, memory
type and exact-mapping guards remain in the runtime. No test assertions or
shader/render algorithms change. This is an iDroid integration contract, not
a claim that the fork implements upstream's stronger one-path policy.
"""
from pathlib import Path
import sys

name, source = sys.argv[1:]
root = Path(source)
changes = {}

def edit(path, pairs):
    p = root / path
    s = p.read_text()
    for before, after in pairs:
        if s.count(before) != 1:
            raise RuntimeError(f"{path}: missing/ambiguous anchor {before[:120]}")
        s = s.replace(before, after)
    changes[p] = s

if name == "metal2vulkan":
    edit("crates/metal2vulkan-runtime/src/device.rs", [
        ("pub(crate) struct Core {\n", """pub(crate) struct Core {
    /// Diagnostic output location, supplied by the embedding application.
    pub(crate) spirv_dump_dir: Option<PathBuf>,
"""),
        ("pub struct DeviceOptions {\n", """pub struct DeviceOptions {
    /// The embedding application has established that affected small fills need updates.
    pub fill_buffer_requires_updates: bool,
    /// The embedding application needs a separate load subpass for own-input passes.
    pub own_inputs_require_load_subpass: bool,
    /// Permit non-coherent host imports only after the runtime's existing safety checks.
    pub allow_non_coherent_host_imports: bool,
    /// Optional diagnostics; no effect on shader translation or rendering results.
    pub spirv_dump_dir: Option<PathBuf>,
"""),
        ("let fill_skips = vulkan12.driver_id == vk::DriverId::QUALCOMM_PROPRIETARY;",
         "let fill_skips = options.fill_buffer_requires_updates;"),
        ("&& vulkan12.driver_id == vk::DriverId::ARM_PROPRIETARY;",
         "&& options.allow_non_coherent_host_imports;"),
        ("adreno_two_subpasses: fill_skips,", "adreno_two_subpasses: options.own_inputs_require_load_subpass,"),
        ("let core = Arc::new(Core {\n", """let core = Arc::new(Core {
            spirv_dump_dir: options.spirv_dump_dir,
"""),
    ])
    edit("crates/metal2vulkan-runtime/src/render.rs", [
        ('let kept = std::env::var_os("M2V_DUMP_SPIRV").is_some();',
         'let kept = core.spirv_dump_dir.is_some();'),
        ('if let Some(dir) = std::env::var_os("M2V_DUMP_SPIRV") {',
         'if let Some(dir) = core.spirv_dump_dir.as_ref() {'),
        ('std::path::Path::new(&dir).join(name)', 'dir.join(name)'),
    ])
elif name == "reims-vgpu":
    edit("crates/reims-vgpu-vulkan/src/rt_platform/device.rs", [
        ("""    let (_, raw) = instance.raw();
    // SAFETY: the instance listed the device and is alive.
    let names =""", """    let (_, raw) = instance.raw();
    // The consumer owns compatibility decisions, including the compiler helper's
    // device. Vulkan 1.2 driver properties are available at the runtime's floor.
    let mut driver_properties = vk::PhysicalDeviceVulkan12Properties::default();
    let mut properties = vk::PhysicalDeviceProperties2::default().push_next(&mut driver_properties);
    // SAFETY: the instance listed the device and is alive.
    unsafe { raw.get_physical_device_properties2(physical.raw(), &mut properties) };
    let (qualcomm, arm) = idroid_driver_compatibility(driver_properties.driver_id);
    options.fill_buffer_requires_updates = qualcomm;
    options.own_inputs_require_load_subpass = qualcomm;
    options.allow_non_coherent_host_imports = arm;
    options.spirv_dump_dir = std::env::var_os("M2V_DUMP_SPIRV").map(std::path::PathBuf::from);
    // SAFETY: the instance listed the device and is alive.
    let names ="""),
        ("""/// What the answers of """, """// Keep the exact existing iDroid driver conditions at the integration boundary.
fn idroid_driver_compatibility(driver: vk::DriverId) -> (bool, bool) {
    (driver == vk::DriverId::QUALCOMM_PROPRIETARY, driver == vk::DriverId::ARM_PROPRIETARY)
}

#[cfg(test)]
#[test]
fn idroid_driver_compatibility_keeps_existing_scope() {
    assert_eq!(idroid_driver_compatibility(vk::DriverId::QUALCOMM_PROPRIETARY), (true, false));
    assert_eq!(idroid_driver_compatibility(vk::DriverId::ARM_PROPRIETARY), (false, true));
    assert_eq!(idroid_driver_compatibility(vk::DriverId::MESA_TURNIP), (false, false));
    assert_eq!(idroid_driver_compatibility(vk::DriverId::MESA_LLVMPIPE), (false, false));
    assert_eq!(idroid_driver_compatibility(vk::DriverId::from_raw(0)), (false, false));
}

/// What the answers of """),
    ])
else:
    raise SystemExit(f"unknown source: {name}")

for p, s in changes.items():
    p.write_text(s)
    print(p.relative_to(root))
