"""gs_ai_keys.py - add / list / switch / remove AI provider keys from the command line (no website needed).

  python gs_ai_keys.py add groq                      (asks for the key without showing it)
  python gs_ai_keys.py add custom --base https://openrouter.ai/api/v1 --model openai/gpt-oss-120b
  python gs_ai_keys.py list | use groq | remove groq | test
Keys are stored in the server database (data/gramsuraksha.db). Run it on the same machine as the server.
"""
import argparse, getpass, sys
import gs_ai, gs_core

def main(argv=None):
    a = argparse.ArgumentParser(); a.add_argument("cmd", choices=["add", "list", "use", "remove", "test"]); a.add_argument("provider", nargs="?")
    a.add_argument("--model", default=""); a.add_argument("--base", default=""); a.add_argument("--no-activate", action="store_true")
    n = a.parse_args(argv); con = gs_core.connect()
    try:
        if n.cmd == "list":
            for p in gs_ai.providers_list(con): print("%-10s %-8s %-12s %-6s %s" % (p["provider"], "key set" if p["configured"] else "-", p["source"] or "", "ACTIVE" if p["active"] else "", p["model"]))
        elif n.cmd == "test": print(gs_ai.test_provider(con)[1])
        else:
            if not n.provider: sys.exit("give a provider: " + ", ".join(gs_ai.KEY_VAR))
            if n.cmd == "add": gs_ai.save_provider(con, n.provider, getpass.getpass("API key (hidden): "), n.model, n.base, not n.no_activate); print("saved", n.provider)
            elif n.cmd == "use": gs_ai.set_active(con, n.provider); print("active:", n.provider)
            else: gs_ai.remove_provider(con, n.provider); print("removed", n.provider)
    except ValueError as e: sys.exit(str(e))
    finally: con.close()

if __name__ == "__main__": main()
