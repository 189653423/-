import resource
import unittest
from offline_exec import check, high_fd_check


class OfflinePreflightTests(unittest.TestCase):
    def args(self):
        return dict(current_uid=1000, current_euid=1000, namespace="net:[2]",
                    interfaces={"lo"}, routes4="", routes6="", soft=16384, hard=16384)

    def test_valid(self):
        check(1000, "net:[1]", **self.args())

    def test_infinite(self):
        check(1000, "net:[1]", **dict(self.args(), soft=resource.RLIM_INFINITY, hard=resource.RLIM_INFINITY))

    def test_reject(self):
        for changes in (dict(current_uid=0), dict(current_euid=0), dict(current_uid=1001),
                        dict(namespace="net:[1]"), dict(interfaces={"lo", "eth0"}),
                        dict(interfaces=set()), dict(routes4="default via 192.0.2.1"),
                        dict(routes6="default via fe80::1"), dict(soft=1024),
                        dict(soft=4096), dict(hard=4096)):
            with self.subTest(changes=changes):
                with self.assertRaises(RuntimeError):
                    check(1000, "net:[1]", **dict(self.args(), **changes))

    def test_actual_high_fd(self):
        soft, _ = resource.getrlimit(resource.RLIMIT_NOFILE)
        if soft != resource.RLIM_INFINITY and soft < 4097:
            self.skipTest("local host descriptor limit too low")
        high_fd_check()


if __name__ == "__main__":
    unittest.main()
