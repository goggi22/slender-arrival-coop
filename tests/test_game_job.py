import os
import subprocess
import sys
import unittest

from game_job import GameJob


@unittest.skipUnless(os.name == "nt", "Windows process tree ownership")
class GameJobTests(unittest.TestCase):
    def test_terminate_waits_for_spawned_child_as_well_as_parent(self):
        script = (
            "import subprocess, sys, time; input(); "
            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            "print(child.pid, flush=True); time.sleep(60)"
        )
        process = subprocess.Popen(
            [sys.executable, "-u", "-c", script], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        job = GameJob()
        try:
            job.assign(process)
            process.stdin.write("\n")
            process.stdin.flush()
            self.assertTrue(process.stdout.readline().strip().isdigit())
            self.assertEqual(job.active_count(), 2)
            job.terminate_and_wait()
            self.assertEqual(job.active_count(), 0)
            process.wait(timeout=3)
        finally:
            job.close()
            if process.poll() is None:
                process.kill()
                process.wait(timeout=3)
            for stream in (process.stdin, process.stdout, process.stderr):
                stream.close()


if __name__ == "__main__":
    unittest.main()
