"""Optional local inference for synthetic studies. No HTTP client or installed agent config."""
from hashlib import file_digest
from pathlib import Path
import json
import re
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "local_data" / "continuity-20261217"
MODEL = WORK / "Qwen3-4B-Q4_K_M.gguf"
ENGINE = WORK / "engine" / "llama-completion.exe"
SHA = {MODEL: "7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5",
       ENGINE: "c312cbe462cd8ab225be4c3f2af342226a7f13f9675f285d67025501d4e7cb57",
       ENGINE.with_name("llama-completion-impl.dll"): "7a2d53f7705fdeb9c9e49b9adbbbd5d9660a1b08678dda3449e06e1b43ea88b8"}


def write_once(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")


def read(path):
    return json.loads(path.read_bytes())


def checksum(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


class Local:
    def __init__(self, mode="initial"):
        self.mode = mode
        for path, expected in SHA.items():
            if checksum(path) != expected:
                raise ValueError(f"Wrong build: {path.name}")
        self.stats = []

    def complete(self, model, messages, tools):
        if model != "replay" or tools.names() or [m.role for m in messages] != ["system", "user"]:
            raise ValueError("unexpected_host_request")
        request = json.loads(messages[1].content)
        first = len(self.stats)
        options = {}
        system = messages[0].content
        if self.mode in ("revised", "followup", "strict"):
            options.update(limit=1400)
        if self.mode == "followup":
            from formats import allowed, response_schema
            options.update(schema=response_schema(allowed(request)))
        if self.mode == "strict":
            from formats import BRIEF, structured
            options.update(schema=structured(request))
            system = BRIEF
            if request.get("correction"):
                system += "\ncorrection にあるエラーを修正してもう一度提出する。"
        if self.mode == "forecast":
            from formats import proposed_columns
            options.update(schema=proposed_columns(request), limit=500)
        if self.mode in ("staged", "refined"):
            if self.mode == "refined":
                from refined import complete
            else:
                from stages import complete
            raw = complete(self, request)
        else:
            raw = self.generate(system, messages[1].content, **options)
        from scripts.discovery.learner import parse_action
        try:
            self.stats[-1]["action"] = parse_action(raw)["action"]
        except (TypeError, ValueError):
            self.stats[-1]["action"] = "invalid"
        if request.get("correction") and first:
            prior = request["correction"].get("report", {})
            self.stats[first-1]["error"] = prior.get("error", "test_failure")
        return {"content": raw, "tool_calls": []}

    def generate(self, system, task, *, seed=19, temperature=0, limit=2600, schema=None):
        if any(x in system or x in task for x in ("<|im_start|>", "<|im_end|>", "<|endoftext|>")):
            raise ValueError("template delimiter")
        prompt = (f"<|im_start|>system\n{system}<|im_end|>\n<|im_start|>user\n{task}<|im_end|>\n"
                  "<|im_start|>assistant\n<think>\n\n</think>\n\n")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.txt"
            path.write_text(prompt, encoding="utf-8", newline="\n")
            structure = Path(tmp) / "output.json"
            write_once(structure, schema or {"type": "object"})
            args = [str(ENGINE), "-m", str(MODEL), "--offline", "--no-warmup", "--no-conversation",
                    "--no-display-prompt", "--no-escape", "--simple-io", "--no-context-shift", "--prio", "-1",
                    "--threads", "6", "--ctx-size", "12288", "--temp", str(temperature),
                    "--seed", str(seed), "-n", str(limit), "-f", str(path), "-jf", str(structure)]
            if self.mode in ("followup", "strict", "forecast", "staged", "refined"):
                args.extend(["--repeat-penalty", "1.05"])
            start = perf_counter()
            proc = subprocess.run(args, cwd=tmp, capture_output=True, timeout=800)
            if proc.returncode:
                error = proc.stderr.decode("utf-8", errors="replace").strip().splitlines()
                print("local process failed", proc.returncode, " ".join(error[-4:])[-480:], flush=True)
                raise RuntimeError("local_inference_failed")
            seconds = perf_counter() - start
            content = proc.stdout.decode("utf-8").strip().removesuffix("[end of text]").strip()
            log = proc.stderr.decode("utf-8", errors="replace")
        prompt_count = re.search(r"prompt eval time\s*=.*?/\s*(\d+) tokens", log)
        total = re.search(r"samplers time\s*=.*?/\s*(\d+) tokens", log)
        if not (prompt_count and total):
            raise ValueError("missing_llama_usage")
        self.stats.append({"input_tokens": int(prompt_count[1]), "sampled_tokens": int(total[1])-int(prompt_count[1]),
                           "seconds": round(seconds, 3)})
        return content
