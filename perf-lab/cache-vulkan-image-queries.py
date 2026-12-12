#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Experimental per-device Metal2Vulkan image-query cache; no production integration."""
import sys
from pathlib import Path
p = Path(sys.argv[1]) / "crates/metal2vulkan-runtime/src/device.rs"
s = p.read_text()
old = """        let mut properties = vk::ImageFormatProperties2::default();
        // SAFETY: the physical device is the instance's, which is Vulkan 1.3.
        unsafe {
            self.instance
                .vk()
                .get_physical_device_image_format_properties2(self.physical, info, &mut properties)
        }
        .ok()
        .map(|()| properties.image_format_properties)"""
new = """        // SAFETY: callers construct a valid Vulkan info and keep its chain live for this call.
        unsafe {
            self.idroid_image_queries.query(info, || {
                let mut properties = vk::ImageFormatProperties2::default();
                self.instance
                    .vk()
                    .get_physical_device_image_format_properties2(self.physical, info, &mut properties)
                    .map(|()| properties.image_format_properties)
            })
        }"""
for a,b in [
    ('pub(crate) struct Core {\n', 'pub(crate) struct Core {\n    idroid_image_queries: IdroidImageQueryCache,\n'),
    ('        let core = Arc::new(Core {\n', '        let core = Arc::new(Core {\n            idroid_image_queries: IdroidImageQueryCache::default(),\n'),
    (old,new),
]:
    if s.count(a) != 1: raise ValueError("nonunique or missing anchor: " + a[:80])
    s = s.replace(a,b,1)
if "struct IdroidImageQueryCache" in s: raise ValueError("already applied")
s += r'''

// iDroid: cache immutable per-device capabilities, not texture allocations.
// Unknown pNext structures always go to the Vulkan driver unchanged.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
struct IdroidImageQueryKey {
    format: i32,
    ty: i32,
    tiling: i32,
    usage: u32,
    flags: u32,
    format_count: u32,
    views: [i32; 16],
}

impl IdroidImageQueryKey {
    // SAFETY: info and its pNext chain must be valid for the Vulkan query.
    unsafe fn of(info: &vk::PhysicalDeviceImageFormatInfo2<'_>) -> Option<Self> {
        let mut key = Self {
            format: info.format.as_raw(),
            ty: info.ty.as_raw(),
            tiling: info.tiling.as_raw(),
            usage: info.usage.as_raw(),
            flags: info.flags.as_raw(),
            format_count: u32::MAX,
            views: [0; 16],
        };
        if !info.p_next.is_null() {
            let ty = unsafe { *info.p_next.cast::<vk::StructureType>() };
            if ty != vk::StructureType::IMAGE_FORMAT_LIST_CREATE_INFO {
                return None;
            }
            let list = unsafe { &*info.p_next.cast::<vk::ImageFormatListCreateInfo<'_>>() };
            let n = list.view_format_count as usize;
            if !list.p_next.is_null() || n > key.views.len() {
                return None;
            }
            if n != 0 {
                if list.p_view_formats.is_null() { return None; }
                let views = unsafe { std::slice::from_raw_parts(list.p_view_formats, n) };
                for (out, format) in key.views.iter_mut().zip(views) {
                    *out = format.as_raw();
                }
            }
            key.format_count = list.view_format_count;
        }
        Some(key)
    }
}

#[derive(Default)]
struct IdroidImageQueryCache {
    entries: Mutex<HashMap<IdroidImageQueryKey, Option<vk::ImageFormatProperties>>>,
}

impl IdroidImageQueryCache {
    unsafe fn query(
        &self,
        info: &vk::PhysicalDeviceImageFormatInfo2<'_>,
        driver: impl FnOnce() -> Result<vk::ImageFormatProperties, vk::Result>,
    ) -> Option<vk::ImageFormatProperties> {
        let key = unsafe { IdroidImageQueryKey::of(info) };
        if let Some(key) = key {
            let entries = self.entries.lock().unwrap_or_else(PoisonError::into_inner);
            if let Some(answer) = entries.get(&key) { return *answer; }
        }
        let answer = match driver() {
            Ok(properties) => Some(properties),
            Err(vk::Result::ERROR_FORMAT_NOT_SUPPORTED) => None,
            Err(_) => return None,
        };
        if let Some(key) = key {
            let mut entries = self.entries.lock().unwrap_or_else(PoisonError::into_inner);
            if entries.len() < 4096 { entries.entry(key).or_insert(answer); }
        }
        answer
    }
}

#[cfg(test)]
mod idroid_image_query_tests {
    use super::*;
    use std::cell::Cell;

    #[test]
    fn identical_queries_hit_and_flags_and_lists_are_distinct() {
        let cache = IdroidImageQueryCache::default();
        let calls = Cell::new(0);
        let driver = || {
            calls.set(calls.get() + 1);
            Ok(vk::ImageFormatProperties::default())
        };
        let a = [vk::Format::R8_UNORM, vk::Format::R8_UINT];
        let b = [vk::Format::R8_UNORM, vk::Format::R8_SINT];
        let mut list_a = vk::ImageFormatListCreateInfo::default().view_formats(&a);
        let mut list_b = vk::ImageFormatListCreateInfo::default().view_formats(&b);
        let info = vk::PhysicalDeviceImageFormatInfo2::default()
            .format(vk::Format::R8_UNORM).ty(vk::ImageType::TYPE_2D)
            .tiling(vk::ImageTiling::OPTIMAL).usage(vk::ImageUsageFlags::SAMPLED)
            .flags(vk::ImageCreateFlags::MUTABLE_FORMAT);
        unsafe {
            let first = info.push_next(&mut list_a);
            for _ in 0..30000 { assert!(cache.query(&first, driver).is_some()); }
            assert_eq!(calls.get(), 1);
            let second = info.push_next(&mut list_b);
            assert!(cache.query(&second, driver).is_some());
            assert!(cache.query(&second.usage(vk::ImageUsageFlags::STORAGE), driver).is_some());
            assert!(cache.query(&info, driver).is_some());
        }
        assert_eq!(calls.get(), 4);
    }

    #[test]
    fn definitive_unsupported_is_cached_but_transient_errors_are_not() {
        let cache = IdroidImageQueryCache::default();
        let calls = Cell::new(0);
        let info = vk::PhysicalDeviceImageFormatInfo2::default();
        unsafe {
            for _ in 0..2 {
                assert!(cache.query(&info, || {calls.set(calls.get()+1); Err(vk::Result::ERROR_OUT_OF_HOST_MEMORY)}).is_none());
            }
            for _ in 0..2 {
                assert!(cache.query(&info, || {calls.set(calls.get()+1); Err(vk::Result::ERROR_FORMAT_NOT_SUPPORTED)}).is_none());
            }
        }
        assert_eq!(calls.get(), 3);
    }

    #[test]
    fn unknown_chain_bypasses_cache() {
        let cache = IdroidImageQueryCache::default();
        let calls = Cell::new(0);
        let mut external = vk::PhysicalDeviceExternalImageFormatInfo::default();
        let info = vk::PhysicalDeviceImageFormatInfo2::default().push_next(&mut external);
        unsafe {
            for _ in 0..2 {
                assert!(cache.query(&info, || {calls.set(calls.get()+1); Ok(vk::ImageFormatProperties::default())}).is_some());
            }
        }
        assert_eq!(calls.get(), 2);
    }
}
'''
p.write_text(s)
print("Experimental cache installed into", p)
