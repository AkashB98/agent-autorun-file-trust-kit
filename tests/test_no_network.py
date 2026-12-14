import socket
import unittest
from unittest import mock

from autorun_trust.demo import run_demo


class NoNetworkTests(unittest.TestCase):
    def test_demo_runs_with_sockets_blocked(self):
        def blocked(*a, **k):
            raise AssertionError("network use attempted")

        with mock.patch.object(socket.socket, "connect", blocked), \
             mock.patch.object(socket, "create_connection", blocked):
            lines = run_demo()
        self.assertTrue(any("caught" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
