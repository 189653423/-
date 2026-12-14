#!/usr/bin/env python3
"""Instrument the original installer startup notification on the disposable CI source only."""
import sys
from pathlib import Path


def apply(source):
    start = source.index("static void watchHome(void) {")
    end = source.index("// An alert on the iOS screen", start)
    old = source[start:end]
    if 'notify_register_dispatch("com.apple.springboard.finishedstartup"' not in old or "rename(part, kHomeReady)" not in old:
        raise ValueError("unexpected upstream home notification implementation")
    replacement = r'''static bool watchHome(void) {
  static int token;
  dispatch_queue_t queue = dispatch_queue_create("dev.idroid.phase7.home", DISPATCH_QUEUE_SERIAL);
  uint32_t status = notify_register_dispatch("com.apple.springboard.finishedstartup", &token, queue, ^(int t) {
    (void)t;
    fprintf(stderr, "phase7-home-event=received\n");
    // This marker is only written in response to the real SpringBoard event.
    // Retry transient file failures without synthesizing a notification.
    for (unsigned attempt = 0; attempt < 5; ++attempt) {
      if (mkdir("/private/var/idroid", 0755) != 0 && errno != EEXIST) {
        fprintf(stderr, "phase7-home-mkdir-error=%d\n", errno);
      } else {
        char part[sizeof kHomeReady + 5];
        snprintf(part, sizeof part, "%s.part", kHomeReady);
        int fd = open(part, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
        ssize_t n = fd >= 0 ? write(fd, "1\n", 2) : -1;
        int saved = n < 0 ? errno : n != 2 ? EIO : 0;
        bool written = n == 2;
        if (fd >= 0 && close(fd) != 0) { saved = errno; written = false; }
        if (written && rename(part, kHomeReady) == 0) {
          fprintf(stderr, "phase7-home-marker=written\n");
          return;
        }
        if (written) saved = errno;
        fprintf(stderr, "phase7-home-marker-error=%d\n", saved);
        unlink(part);
      }
      sleep(1);
    }
    fprintf(stderr, "phase7-home-marker=failed\n");
  });
  fprintf(stderr, "phase7-home-notify-register=%u\n", status);
  if (status != NOTIFY_STATUS_OK) return false;
  // Independent, uniquely named local control. Never post the actual
  // SpringBoard event or use this control to publish kHomeReady.
  static int control;
  char name[96];
  snprintf(name, sizeof name, "dev.idroid.phase7.home.control.%d", getpid());
  uint32_t registration = notify_register_dispatch(name, &control, queue, ^(int t) {
    fprintf(stderr, "phase7-home-control=received\n");
    notify_cancel(t);
  });
  fprintf(stderr, "phase7-home-control-register=%u\n", registration);
  if (registration == NOTIFY_STATUS_OK) {
    uint32_t posted = notify_post(name);
    fprintf(stderr, "phase7-home-control-post=%u\n", posted);
    if (posted != NOTIFY_STATUS_OK) notify_cancel(control);
  }
  return true;
}

'''
    source = source[:start] + replacement + source[end:]
    anchor = "    watchHome();  // first: SpringBoard may finish while the inbox is scanned"
    if source.count(anchor) != 1:
        raise ValueError("unexpected installer main")
    source = source.replace(anchor, "    if (!watchHome()) return 1; // launchd retries failed registration")
    return source


if __name__ == "__main__":
    path = Path(sys.argv[1]) / "guest/installer/idroid-installd.m"
    path.write_text(apply(path.read_text()))
