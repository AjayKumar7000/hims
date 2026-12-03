r"""Check the AI summary agent with the real local model (Llama 3.1 in Ollama) on FAKE notes.

Run from the hims folder:  backend\.venv\Scripts\python.exe scripts\summary_agent_check.py [out.json]
Needs Ollama running with the model installed (ollama pull llama3.1:8b). Nothing leaves this machine,
nothing is written to the database. On a CPU-only machine one run can take several minutes."""
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.stdout.reconfigure(encoding="utf-8")

from fastapi import HTTPException  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.services import summary_agent as agent  # noqa: E402
from fake_admission import IDENTIFIERS, adm, meds  # noqa: E402

s = get_settings()
print(f"Model: {s.summary_agent_model} at {s.ai_base_url} | context {s.summary_agent_num_ctx} tokens")

prompt = agent.build_prompt(adm, meds)
leaks = [x for x in IDENTIFIERS if x in prompt]
print("De-identification:", "OK - no name/UHID/phone in the prompt" if not leaks else f"LEAK: {leaks}")

t = time.time()
try:
    reply = agent._call_llm(prompt)
    result = agent._parse(reply)
except HTTPException as e:
    sys.exit(f"The local model could not run: {e.detail}")
print(f"\nAnswered in {time.time() - t:.0f}s | model {reply.get('model')} | stop {reply.get('done_reason')} | "
      f"tokens in {reply.get('prompt_eval_count')} out {reply.get('eval_count')}")
if (reply.get("prompt_eval_count") or 0) >= s.summary_agent_num_ctx:
    print("WARNING: the prompt filled the whole context window; raise HIMS_SUMMARY_AGENT_NUM_CTX.")

print("\n=== MISSING ===")
for m in result["missing"]:
    print(" -", m)
print("\n=== CONFLICTS ===")
for c in result["conflicts"]:
    print(" -", c)
print("\n=== SECTIONS ===")
for key, text in result["sections"].items():
    flagged = agent.unsupported_numbers(prompt, text)
    print(f"\n[{key}]" + (f"   <-- NUMBERS NOT IN NOTES: {flagged}" if flagged else ""))
    print(text or "(empty)")
if len(sys.argv) > 1:
    with open(sys.argv[1], "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
