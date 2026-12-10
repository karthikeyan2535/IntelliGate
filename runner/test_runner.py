"""Linux-only isolation integration test; run against the guard, without Docker."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.work = Path(self.root.name, "work")
        self.work.mkdir()
        self.patch = patch.object(server, "WORK_ROOT", str(self.work))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.assertTrue(server.isolation_ready(), "Linux isolation prerequisites missing")

    def run_code(self, code, expected="ok"):
        return server.execute({"language": "python", "code": code,
                               "test_cases": [{"input": "", "expected": expected}]})

    def test_harmless_python(self):
        result = self.run_code("print('ok')")
        self.assertEqual(result["status"], "accepted")

    def test_harmless_cpp(self):
        result = server.execute({"language": "cpp", "code": '#include <iostream>\nint main(){std::cout << "ok\\n";}',
                                 "test_cases": [{"input": "", "expected": "ok"}]})
        self.assertEqual(result["status"], "accepted", result)

    def test_harmless_java(self):
        result = server.execute({"language": "java", "code": 'public class Main { public static void main(String[] args) { System.out.println("ok"); } }',
                                 "test_cases": [{"input": "", "expected": "ok"}]})
        self.assertEqual(result["status"], "accepted", result)

    def test_cannot_read_supervisor_or_socket(self):
        result = self.run_code("import os\nprint(os.path.exists('/run/runner/runner.sock'))", "False")
        self.assertEqual(result["status"], "accepted")
        result = self.run_code("print(open('/proc/self/environ','rb').read())")
        self.assertNotEqual(result["status"], "accepted")

    def test_no_network(self):
        result = self.run_code("import socket\nsocket.socket()")
        self.assertNotEqual(result["status"], "accepted")

    def test_cannot_detach_child(self):
        result = self.run_code("import os\nos.setsid()")
        self.assertNotEqual(result["status"], "accepted")

    def test_timeout_kills_process_group(self):
        directory = self.work / "timeout"
        directory.mkdir()
        source = directory / "solution.py"
        marker = self.work / "marker"
        source.write_text("import subprocess,time\nsubprocess.Popen(['python3','-c',\"import time;time.sleep(1);open('" + str(marker) + "','w').write('escaped')\"])\ntime.sleep(5)")
        result = server.run_process(["python3", "solution.py"], str(directory), timeout=.2)
        self.assertEqual(result["status"], "time_limit_exceeded")
        import time
        time.sleep(1.2)
        self.assertFalse(marker.exists())

    def test_output_cap(self):
        result = self.run_code("print('x'*100000)")
        self.assertEqual(result["status"], "output_limit_exceeded")
        self.assertLessEqual(len(result["runtime_stdout"].encode()), server.MAX_OUTPUT)


if __name__ == "__main__":
    unittest.main()
