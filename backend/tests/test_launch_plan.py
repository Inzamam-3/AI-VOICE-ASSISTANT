import socket
import unittest

from launch_plan import available, media_port


class LaunchPlanTests(unittest.TestCase):
    def test_occupied_port_gets_a_distinct_fallback(self):
        with socket.socket() as existing:
            existing.bind(("127.0.0.1", 0))
            existing.listen()
            preferred = existing.getsockname()[1]
            used = set()
            first = available(preferred, socket.SOCK_STREAM, used)
            second = available(preferred, socket.SOCK_STREAM, used)
            self.assertNotEqual(preferred, first)
            self.assertNotEqual(first, second)

    def test_media_ports_are_distinct(self):
        used = set()
        self.assertNotEqual(media_port(socket.SOCK_DGRAM, used), media_port(socket.SOCK_DGRAM, used))
