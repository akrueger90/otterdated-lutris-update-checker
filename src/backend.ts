import { callable } from "@decky/api";
import { name as PLUGIN_NAME } from "../plugin.json";
import { t } from "./i18n";

export interface Result {
  status: "update" | "maybe" | "current" | "unknown";
  source: "steam" | null;
  installed: string | null;
  files_date: number;
  checked: number;
  /** Missing in results of older versions, which read the files at every check. */
  files_read?: number;
  build?: string | null;
  latest_date?: number | null;
  notes?: { title: string; date: number } | null;
  steam_name?: string | null;
  dlc_count?: number;
  dlc_problem?: string;
}
/** What checker.py says instead of a text about a game whose files are missing. */
export const NO_FILES = "no_files";
/** How game_records.py sorts the games, in the order in which the panel shows them. */
export const GROUPS = ["update", "maybe", "unassigned", "no_result", "no_files", "current", "ignored"] as const;

export interface SteamGame { id: number; name: string }
export interface Game {
  key: string;
  name: string;
  group: (typeof GROUPS)[number];
  steam_id?: number | null;
  candidates?: SteamGame[];
  ignored?: boolean;
  problem?: string;
  exe?: string;
  result?: Result;
}
export interface Overview {
  checking: boolean;
  error: string;
  progress: { done?: number; total?: number; name?: string };
  last_check: number;
  games: Game[];
}
export interface News { id: string; key: string; name: string; kind: "update" | "dlc"; text: string }

/** What to show the user about something that was thrown. */
export const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));

const send = callable<[string, string, ...unknown[]], unknown>("ask");
const AGAIN = [0, 3000, 8000]; // when to ask, in ms
const GIVE_UP = 16000;
let count = 0;

/**
 * Asks the plugin's background service. Checks that the answer belongs to the question,
 * and asks again if there is none, for example while the service is still starting.
 */
function ask<T>(method: string, ...args: unknown[]): Promise<T> {
  const token = `${Date.now()}-${++count}`;
  let foreign = "";
  return new Promise<T>((resolve, reject) => {
    const timers = AGAIN.map((delay) => setTimeout(() => {
      send(token, method, ...args).then((answer) => {
        const a = answer as { token?: string; value?: T; problem?: string } | null;
        if (a?.token !== token) {
          foreign = JSON.stringify(answer)?.slice(0, 300) ?? "undefined";
        } else if (a.problem) {
          done(() => reject(new Error(a.problem)));
        } else {
          done(() => resolve(a.value as T));
        }
      }, (e) => { foreign = `${e} ${(e as { pythonTraceback?: string })?.pythonTraceback ?? ""}`.slice(-400); });
    }, delay));
    timers.push(setTimeout(async () => {
      const log = await startLog();
      reject(new Error([
        t("The plugin's background service doesn't answer."),
        foreign && `${t("Instead came")}: ${foreign}`,
        `start.log: ${log}`,
      ].filter(Boolean).join(" ")));
    }, GIVE_UP));
    const done = (finish: () => void) => {
      timers.forEach(clearTimeout);
      finish();
    };
  });
}

export const getOverview = () => ask<Overview>("get_overview");
export const startCheck = () => ask<void>("start_check");
export const getNews = () => ask<News[]>("get_news");
export const newsShown = (ids: string[]) => ask<void>("news_shown", ids);
export const confirmCurrent = (key: string, build: string) => ask<void>("confirm_current", key, build);
export const setIgnored = (key: string, ignored: boolean) => ask<void>("set_ignored", key, ignored);
export const searchSteam = (text: string) => ask<SteamGame[]>("search_steam", text);
export const setSteamId = (key: string, appid: number) => ask<void>("set_steam_id", key, appid);

/** What the background service wrote down while it started. Comes another way than the answers. */
async function startLog(): Promise<string> {
  try {
    const token = (window as unknown as { deckyAuthToken?: string }).deckyAuthToken ?? "";
    const response = await fetch(`http://127.0.0.1:1337/plugins/${encodeURIComponent(PLUGIN_NAME)}/data/start.log`, {
      headers: { "X-Decky-Auth": token },
      cache: "no-store",
    });
    if (!response.ok) return `HTTP ${response.status}`;
    const log = (await response.text()).trim();
    // Python lists where it was with the innermost place first, a normal error has it last
    const stuck = log.search(/^(Timeout|Fatal Python error)/m);
    return stuck < 0 ? log.slice(-900) : `${log.slice(0, 60)}… ${log.slice(stuck, stuck + 800)}`;
  } catch (e) {
    return String(e);
  }
}
