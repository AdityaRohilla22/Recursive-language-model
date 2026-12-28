import contextlib
import io
import signal
import traceback


class PythonREPL:
    def __init__(self, initial_vars=None, max_output_chars=4000, timeout_sec=10):
        self.namespace = dict(initial_vars or {})
        self.max_output_chars = max_output_chars
        self.timeout_sec = timeout_sec

    def _truncate(self, text):
        if len(text) <= self.max_output_chars:
            return text, False
        dropped = len(text) - self.max_output_chars
        clipped = (
            text[: self.max_output_chars]
            + f"\n... [truncated {dropped} chars; total {len(text)} chars]"
        )
        return clipped, True

    def run(self, code):
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        error = None

        def _on_timeout(signum, frame):
            raise TimeoutError(f"Execution timed out after {self.timeout_sec}s")

        old_handler = signal.getsignal(signal.SIGALRM)
        signal.signal(signal.SIGALRM, _on_timeout)
        signal.alarm(self.timeout_sec)
        try:
            with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
                # Share one dict for globals and locals so functions/comprehensions see sibling vars.
                exec(code, self.namespace, self.namespace)
        except Exception:
            error = traceback.format_exc()
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old_handler)
        stdout, out_trunc = self._truncate(stdout_buf.getvalue())
        stderr, err_trunc = self._truncate(stderr_buf.getvalue())
        return {
            "stdout": stdout,
            "stderr": stderr,
            "error": error,
            "truncated": out_trunc or err_trunc,
        }
if __name__ == "__main__":
    r = PythonREPL(initial_vars={"context": "alpha\nbeta\ngamma"})
    print(r.run("x = len(context.splitlines()); print('lines:', x)"))
    print(r.run("print('persisted x:', x)"))
    print(r.run("1 / 0"))