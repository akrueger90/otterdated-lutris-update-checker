import { ButtonItem, ConfirmModal, DropdownItem, PanelSection, PanelSectionRow, TextField, showModal, staticClasses } from "@decky/ui";
import { addEventListener, definePlugin, removeEventListener, toaster } from "@decky/api";
import { useCallback, useEffect, useRef, useState } from "react";
import { name as PLUGIN_NAME } from "../plugin.json";
import {
  confirmCurrent, errorText, getNews, getOverview, GROUPS, newsShown, NO_FILES, searchSteam, setIgnored, setSteamId, startCheck,
  type Game, type Overview,
} from "./backend";
import { locale, t } from "./i18n";
import { OtterIcon } from "./OtterIcon";

const date = (seconds?: number | null) => (seconds ? new Date(seconds * 1000).toLocaleDateString(locale()) : "?");

function toast(title: string, body: string) {
  toaster.toast({ title, body, icon: <OtterIcon />, duration: 8000 });
}

const logError = (e: unknown) => console.error(PLUGIN_NAME, e);
const shown = new Set<string>(); // two checks may finish before the service knows what was shown

async function notify() {
  const news = (await getNews()).filter((n) => !shown.has(n.id));
  if (!news.length) return;
  news.forEach((n) => shown.add(n.id));
  newsShown(news.map((n) => n.id)).catch(logError);
  // The first check may find a lot at once
  if (news.length > 4) {
    const names = [...new Set(news.map((n) => n.name))];
    toast(t("News for {n} games").replace("{n}", String(names.length)), names.join(", "));
    return;
  }
  for (const n of news) toast(n.kind === "dlc" ? t("New DLC") : t("Update available"), n.text ? `${n.name}: ${n.text}` : n.name);
}

const problemText = (problem: string) =>
  problem === NO_FILES ? t("The game's files can't be reached. Is the drive connected?") : problem;

function describe({ result: r, problem, exe }: Game): string {
  const lines: string[] = [];
  if (problem === NO_FILES && r) {
    lines.push(`${t("Drive not connected. Compared with the files as they were on")} ${date(r.files_read ?? r.checked)}`);
  } else if (problem) {
    lines.push(`${t("The last check failed")}: ${problemText(problem)}`);
  }
  if (problem === NO_FILES && exe) lines.push(`${t("Expected at")}: ${exe}`);
  if (!r) return lines.join("\n") || t("Not checked yet");
  if (!r.source) return [...lines, t("Not found on Steam for certain. Choose the game yourself.")].join("\n");
  lines.push(`${t("Installed")}: ${r.installed ? `${r.installed}, ` : ""}${t("files from")} ${date(r.files_date)}`);
  lines.push(r.status === "unknown"
    ? t("Steam doesn't say how new this game is.")
    : `Steam: ${t("build from")} ${date(r.latest_date)}`);
  if (r.notes) lines.push(`${t("Latest patch notes")}: ${r.notes.title} (${date(r.notes.date)})`);
  if (r.status === "maybe") lines.push(t("The program is much older than the build on Steam. Better have a look."));
  if (r.dlc_count) lines.push(`${t("DLCs on Steam")}: ${r.dlc_count}`);
  if (r.dlc_problem) lines.push(`${t("Its DLCs couldn't be looked up")}: ${r.dlc_problem}`);
  return lines.join("\n");
}

/** The one line below a game's name in the list. */
function summary({ group, problem, result }: Game): string | undefined {
  if (group === "ignored" || group === "no_files") return undefined; // the group says it once for all
  if (problem && problem !== NO_FILES) return problem;
  const dates = result?.status === "update" && `${date(result.files_date)} → ${date(result.latest_date)}`;
  return [dates, problem && t("Drive not connected")].filter(Boolean).join(" · ") || undefined;
}

function GameDialog({ game, changed, closeModal }: { game: Game; changed: () => void; closeModal?: () => void }) {
  const { result } = game;
  const [title, setTitle] = useState(game.name);
  const [found, setFound] = useState(game.candidates ?? []);
  const [busy, setBusy] = useState(false);
  const [hint, setHint] = useState("");

  const attempt = async (action: () => Promise<void>) => {
    setBusy(true);
    setHint("");
    try {
      await action();
    } catch (e) {
      setHint(`${t("That didn't work")}: ${errorText(e)}`);
    } finally {
      setBusy(false);
    }
  };
  const decide = (decision: () => Promise<void>) => attempt(async () => {
    await decision();
    changed();
    closeModal?.();
  });
  const search = () => attempt(async () => {
    const games = await searchSteam(title);
    setFound(games);
    if (!games.length) setHint(t("Nothing found. Try another title."));
  });

  const build = result?.build;
  const options = found.map((c) => ({ data: c.id, label: c.name }));
  // What is chosen at the moment may come from the game's files instead of a search
  if (game.steam_id && !found.some((c) => c.id === game.steam_id)) {
    options.unshift({ data: game.steam_id, label: result?.steam_name ?? String(game.steam_id) });
  }
  return (
    <ConfirmModal strTitle={game.name} bAlertDialog strOKButtonText={t("Close")} onOK={closeModal} onCancel={closeModal}>
      <div style={{ whiteSpace: "pre-line", marginBottom: 12 }}>{[describe(game), hint].filter(Boolean).join("\n\n")}</div>
      {result?.source === "steam" && build && result.status !== "current" && (
        <ButtonItem layout="below" disabled={busy} onClick={() => decide(() => confirmCurrent(game.key, build))}>
          {t("I have the newest version")}
        </ButtonItem>
      )}
      {options.length > 0 && (
        <DropdownItem
          label={t("Game on Steam")}
          strDefaultLabel={t("Choose…")}
          rgOptions={options}
          selectedOption={game.steam_id}
          disabled={busy}
          onChange={(o) => decide(() => setSteamId(game.key, o.data))}
        />
      )}
      <TextField label={t("Title or number on Steam")} value={title} onChange={(e) => setTitle(e.target.value)} />
      <ButtonItem layout="below" disabled={busy || !title.trim()} onClick={search}>
        {busy ? t("Searching…") : t("Search on Steam")}
      </ButtonItem>
      <ButtonItem layout="below" disabled={busy} onClick={() => decide(() => setIgnored(game.key, !game.ignored))}>
        {game.ignored ? t("Check this game again") : t("Don't check this game")}
      </ButtonItem>
    </ConfirmModal>
  );
}

const byName = (a: Game, b: Game) => a.name.localeCompare(b.name, locale(), { numeric: true, sensitivity: "base" });

const TITLES: Record<Game["group"], string> = {
  update: "Update available", maybe: "Maybe outdated", unassigned: "Not assigned", no_result: "Without a result",
  no_files: "Files not reachable", current: "Up to date", ignored: "Not checked",
};

function Panel() {
  const [data, setData] = useState<Overview | null>(null);
  const [failed, setFailed] = useState("");
  // Only one question at a time, so that an old answer can't replace a newer one
  const loading = useRef(false);
  const again = useRef(false);
  const load = useCallback(async () => {
    again.current = true;
    if (loading.current) return;
    loading.current = true;
    try {
      while (again.current) {
        again.current = false;
        setData(await getOverview());
        setFailed("");
      }
    } catch (e) {
      setFailed(`${t("The game list can't be loaded")}: ${errorText(e)}`);
    } finally {
      loading.current = false;
    }
  }, []);
  useEffect(() => {
    load();
    addEventListener("overview_changed", load);
    addEventListener("check_finished", load);
    return () => {
      removeEventListener("overview_changed", load);
      removeEventListener("check_finished", load);
    };
  }, [load]);

  const check = () => {
    setData((d) => d && { ...d, checking: true, progress: {} });
    startCheck().then(load, (e) => {
      setData((d) => d && { ...d, checking: false });
      setFailed(`${t("The check can't be started")}: ${errorText(e)}`);
    });
  };
  // The events may get lost as well
  const checking = !!data?.checking;
  useEffect(() => {
    if (!checking) return;
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, [checking, load]);
  const { done = 0, total, name } = data?.progress ?? {};
  let label = t("Check now");
  let hint = data?.last_check ? `${t("Last check")}: ${new Date(data.last_check * 1000).toLocaleString(locale())}` : "";
  if (failed) {
    label = t("Try again");
    hint = failed;
  } else if (!data) {
    label = t("Loading games…");
  } else if (data.checking) {
    label = total ? `${t("Checking…")} ${done + 1}/${total}` : t("Checking…");
    hint = name ?? "";
  } else if (data.error) {
    hint = `${t("Not all games could be checked. The plugin tries again later")}: ${data.error}`;
  } else if (!data.games.length) {
    hint = t("No Windows games found in Lutris.");
  }

  return (
    <>
      <PanelSection>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={failed ? load : check} disabled={!failed && (!data || checking)} description={hint}>
            {label}
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
      {data && GROUPS.map((group) => {
        const games = data.games.filter((g) => g.group === group).sort(byName);
        return games.length > 0 && (
          <PanelSection key={group} title={`${t(TITLES[group])} (${games.length})`}>
            {group === "no_files" && (
              <PanelSectionRow><div style={{ fontSize: 12, opacity: 0.7 }}>{t("Is the drive with these games connected?")}</div></PanelSectionRow>
            )}
            {games.map((game) => (
              <PanelSectionRow key={game.key}>
                <ButtonItem
                  layout="below"
                  description={summary(game)}
                  onClick={() => showModal(<GameDialog game={game} changed={load} />)}
                >
                  {game.name}
                </ButtonItem>
              </PanelSectionRow>
            ))}
          </PanelSection>
        );
      })}
    </>
  );
}

export default definePlugin(() => {
  const onChecked = () => { notify().catch(logError); };
  addEventListener("check_finished", onChecked);
  onChecked(); // what was found while Steam's interface wasn't running
  return {
    name: PLUGIN_NAME,
    titleView: <div className={staticClasses.Title}>{PLUGIN_NAME}</div>,
    content: <Panel />,
    icon: <OtterIcon />,
    onDismount: () => removeEventListener("check_finished", onChecked),
  };
});
