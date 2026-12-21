// /llms.txt: the repository's own llms.txt, read when the site is built, so there is one copy to
// keep true (scripts/check_docs.py checks its links).
import llms from "../../../llms.txt?raw";

export function GET() {
  return new Response(llms, { headers: { "Content-Type": "text/plain; charset=utf-8" } });
}
