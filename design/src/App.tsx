import { FormEvent, useEffect, useMemo, useRef, useState } from "react";

const API_BASE = "";
// Mock data is only used to preview the screen without a server (VITE_USE_MOCK=1). In the real app, a server failure shows an error message.
const USE_MOCK = import.meta.env.VITE_USE_MOCK === "1";
// A story already in progress that visitors can open and continue; set at build time on the demo deployment.
const SAMPLE: Work | null = import.meta.env.VITE_SAMPLE_WORK ? JSON.parse(import.meta.env.VITE_SAMPLE_WORK) : null;
const OFFLINE = "Couldn't reach the server. Please try again in a moment.";

type Work = { id: string; title: string; target: number };
type Episode = { ep: number; summary: string };
type Option = {
  axis_label: string;
  title: string;
  summary: string;
  new_elements: string | string[];
};
type Pending = { key: string; label: string };
type GraphNode = { key: string; name: string; tier_label: string; status_label?: string };
type GraphEdge = { from: string; to: string; label: string };

const mockOptions: Option[] = [
  {
    axis_label: "Payoff",
    title: "Playing the Hidden Card",
    summary:
      "In front of everyone, Seo-yun points out the contradiction in the ledger and turns the tide.",
    new_elements: "The secret royal ledger · A black seal",
  },
  {
    axis_label: "Rising tension",
    title: "Supper Before the Storm",
    summary:
      "They sit at one table, each hiding their true thoughts. Beneath the calm talk, suspicion deepens.",
    new_elements: "A suspicious invitation · An empty chair",
  },
  {
    axis_label: "Relationship",
    title: "The Price of Trust",
    summary:
      "Do-gyeom offers to help Seo-yun in exchange for a single promise. The distance between them changes.",
    new_elements: "A childhood promise",
  },
  {
    axis_label: "Foreshadowing payoff",
    title: "Whose Red Knot Is It?",
    summary:
      "The red knot from the first episode turns out to be tied to the missing maid.",
    new_elements: "The maid Yeon-hwa · The underground corridor",
  },
];

const mockEpisodes: Episode[] = [
  { ep: 12, summary: "Seo-yun got her hands on the royal ledger in the library at night." },
  { ep: 11, summary: "Do-gyeom shook off the pursuers and made Seo-yun an unexpected offer." },
  { ep: 10, summary: "The red knot emblem turned up again at the masquerade." },
  { ep: 9, summary: "Seo-yun learned that the Northern Merchant Guild kept a second set of books." },
  { ep: 8, summary: "Tae-ha doubted Seo-yun's identity, yet called off the pursuit." },
  { ep: 7, summary: "The code in the old letter led to the constellations of the royal palace." },
  { ep: 6, summary: "With Do-gyeom's help, Seo-yun slipped into the forbidden library." },
];

const mockText = `The rain didn't stop until well past midnight.

Seo-yun rested her fingertips on the damp windowsill. At the far end of the garden, a single lantern flickered three times, like a promise.

"You're late."

She didn't need to turn around to know who it was. Do-gyeom always arrived with a cool scent of pine before he made any sound at all.

He set an old ledger on the table. In the middle of its black cover was a seal that did not belong to the royal house.

Seo-yun opened the first page. Among the familiar names, one belonging to a dead man stood out sharply.

"Where did you find this?"

Instead of answering, Do-gyeom looked out the window.

"There's something we have to decide first. Whether you're going to bring this name into the light."

The silence stretched. Seo-yun did not close the ledger.

"I will. This time, no one will be able to look away."`;

const baseNodes: GraphNode[] = [
  { key: "seoyun", name: "Seo-yun Han", tier_label: "Lead" },
  { key: "dogyeom", name: "Do-gyeom Kang", tier_label: "Lead" },
  { key: "taeha", name: "Tae-ha Yu", tier_label: "Supporting" },
  { key: "yeonhwa", name: "Yeon-hwa", tier_label: "Supporting" },
  { key: "chamberlain", name: "Chamberlain Kim", tier_label: "Minor" },
];

const baseEdges: GraphEdge[] = [
  { from: "seoyun", to: "dogyeom", label: "Uneasy alliance" },
  { from: "seoyun", to: "taeha", label: "Wary" },
  { from: "dogyeom", to: "taeha", label: "Old rivals" },
  { from: "seoyun", to: "yeonhwa", label: "Tracking clues" },
  { from: "yeonhwa", to: "chamberlain", label: "Secret deal" },
];

class ApiMessageError extends Error {}

async function request<T>(
  path: string,
  options: RequestInit,
  fallback: T,
): Promise<T> {
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers: { "Content-Type": "application/json", ...options.headers },
    });
    let data;
    try {
      data = await response.json();
    } catch {
      if (USE_MOCK) return fallback;
      throw new ApiMessageError(OFFLINE);
    }
    if (!response.ok) {
      if (data?.summary) throw new ApiMessageError(data.summary);
      if (USE_MOCK) return fallback;
      throw new ApiMessageError(OFFLINE);
    }
    return data;
  } catch (error) {
    if (error instanceof ApiMessageError) throw error;
    if (!USE_MOCK) throw new ApiMessageError(OFFLINE);
    await new Promise((resolve) => setTimeout(resolve, 350));
    return fallback;
  }
}

// Receives the progress the server streams back (server-sent events). The last event is done or error.
async function streamPost(path: string, body: unknown, onEvent: (event: any) => void) {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch {
    throw new ApiMessageError(OFFLINE);
  }
  if (!response.ok || !response.body) {
    const data = await response.json().catch(() => null);
    throw new ApiMessageError(data?.summary || OFFLINE);
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    let cut;
    while ((cut = buffer.indexOf("\n\n")) >= 0) {
      const line = buffer.slice(0, cut).split("\n").find((l) => l.startsWith("data: "));
      buffer = buffer.slice(cut + 2);
      if (line) onEvent(JSON.parse(line.slice(6)));
    }
  }
}

function elementsText(value: string | string[]) {
  return Array.isArray(value) ? value.join(" · ") : value;
}

function Icon({
  name,
  size = 18,
}: {
  name: "book" | "plus" | "spark" | "check" | "users" | "pen" | "arrow";
  size?: number;
}) {
  const paths = {
    book: <><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" /><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2Z" /></>,
    plus: <><path d="M12 5v14M5 12h14" /></>,
    spark: <><path d="m12 3-1.2 4.1a5.3 5.3 0 0 1-3.7 3.7L3 12l4.1 1.2a5.3 5.3 0 0 1 3.7 3.7L12 21l1.2-4.1a5.3 5.3 0 0 1 3.7-3.7L21 12l-4.1-1.2a5.3 5.3 0 0 1-3.7-3.7Z" /></>,
    check: <path d="m5 12 4 4L19 6" />,
    users: <><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" /><circle cx="9" cy="7" r="4" /><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" /></>,
    pen: <><path d="M12 20h9" /><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z" /></>,
    arrow: <><path d="M5 12h14M13 6l6 6-6 6" /></>,
  };
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {paths[name]}
    </svg>
  );
}

function CreateWork({ onCreated }: { onCreated: (work: Work) => void }) {
  const [text, setText] = useState("");
  const [loading, setLoading] = useState(false);
  const [toast, setToast] = useState("");
  const [setup, setSetup] = useState<{
    workId: string;
    summary: string;
    pending: Pending[];
    title: string;
    target: number;
  } | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!text.trim()) return setToast("Please write the story you'd like to tell.");
    setLoading(true);
    try {
      const work = await request<{
        work_id: string;
        title?: string;
        target_eps?: number;
        summary: string;
        pending: Pending[];
      }>(
        "/api/works/setup",
        { method: "POST", body: JSON.stringify({ text }) },
        {
          work_id: "mock-work",
          summary:
            "Here's the setup: a 100-episode romance fantasy about Seo-yun Han, a royal scribe who came back from her own execution, and her teasing ally Do-gyeom Kang as they chase the palace's secrets.",
          pending: [
            { key: "taeha", label: "Tae-ha Yu, a royal knight (Supporting) who suspects Seo-yun" },
            { key: "yeonhwa", label: "Yeon-hwa, a maid who holds the key to the disappearance" },
          ],
        },
      );
      const firstSentence = text.split(/[.!?。]/)[0].trim();
      const targetMatch = text.match(/(\d+)\s*(?:episodes?|eps?|화)/i);
      setSetup({
        workId: work.work_id,
        summary: work.summary,
        pending: work.pending || [],
        title: work.title || firstSentence || "New story",
        target: work.target_eps || (targetMatch ? Number(targetMatch[1]) : 100),
      });
    } catch (error) {
      setToast(error instanceof Error ? error.message : "Couldn't create the story.");
    } finally {
      setLoading(false);
    }
  }

  async function decide(item: Pending, approve: boolean) {
    if (!setup) return;
    try {
      const result = await request<{ summary: string }>(
        `/api/works/${setup.workId}/pending/${item.key}`,
        { method: "POST", body: JSON.stringify({ approve }) },
        { summary: approve ? "Added the character to the story setup." : "Removed the character suggestion." },
      );
      setSetup({
        ...setup,
        pending: setup.pending.filter((pendingItem) => pendingItem.key !== item.key),
      });
      setToast(result.summary);
    } catch (error) {
      setToast(error instanceof Error ? error.message : "Couldn't process the character suggestion.");
    }
  }

  // Each visitor gets a private copy of the sample, so their episodes never mix with anyone else's.
  async function openSample() {
    if (!SAMPLE) return;
    setLoading(true);
    try {
      const d = await request<{ work_id: string; title: string; target_eps: number }>("/api/works/sample", { method: "POST" },
        { work_id: SAMPLE.id, title: SAMPLE.title, target_eps: SAMPLE.target });
      const work = { id: d.work_id, title: d.title, target: d.target_eps };
      localStorage.setItem("gongdong-work", JSON.stringify(work));
      onCreated(work);
    } catch (error) {
      setToast(error instanceof Error ? error.message : "Couldn't open the sample story.");
    }
    setLoading(false);
  }

  function startWriting() {
    if (!setup || setup.pending.length) return;
    const work = { id: setup.workId, title: setup.title, target: setup.target };
    localStorage.setItem("gongdong-work", JSON.stringify(work));
    onCreated(work);
  }

  return (
    <main className="create-shell">
      {toast && <Toast message={toast} onClose={() => setToast("")} />}
      <div className="create-brand"><span><Icon name="pen" size={17} /></span> Novel Agent</div>
      <section className={`create-card ${setup ? "reviewing" : ""}`}>
        <header>
          <p className="eyebrow">Start a new serial</p>
          <h1>{setup ? "Here's how I set up your story" : "What story shall we write together?"}</h1>
          {!setup && (
            <p>
              Describe the story you want to write, in any form. A title, length,
              or your lead's personality and way of speaking is plenty. The AI
              will fill in any characters you need.
            </p>
          )}
        </header>
        {!setup ? (
          <form onSubmit={submit}>
            <div className="story-input-wrap">
              <textarea
                aria-label="The story you want to write"
                value={text}
                onChange={(event) => setText(event.target.value)}
                placeholder="The Palace Where the Moon Sleeps. Romance fantasy, about 100 episodes. A royal scribe who came back from her own execution uncovers the palace's secrets. Seo-yun is cold but gentle with the weak; Do-gyeom is a teasing, easygoing ally."
                rows={9}
                disabled={loading}
              />
              <span>{text.length} chars</span>
            </div>
            {loading && (
              <div className="setup-loading" role="status">
                <span className="loading-spark"><Icon name="spark" size={18} /></span>
                <div>
                  <strong>Setting up your story</strong>
                  <p>Looking over the characters and the world. This can take 10 to 20 seconds.</p>
                </div>
              </div>
            )}
            <div className="create-footer">
              <p><Icon name="spark" size={14} /> Anything the AI writes or records is finalized only after you check it. Your story is kept in this browser only; other visitors can't see it.</p>
              <button className="primary-button" disabled={loading || !text.trim()}>
                {loading ? "Setting up your story" : "Create story"}
                {!loading && <Icon name="arrow" />}
              </button>
            </div>
            {SAMPLE && (
              <div className="sample-work">
                <p>Or open a sample serial that is already under way, and write its next episode.</p>
                <button type="button" className="secondary-button" disabled={loading} onClick={openSample}>
                  Open the sample
                </button>
              </div>
            )}
          </form>
        ) : (
          <div className="setup-review">
            <div className="setup-summary">
              <span><Icon name="spark" size={19} /></span>
              <p>{setup.summary}</p>
            </div>
            {setup.pending.length > 0 ? (
              <section className="setup-pending">
                <div className="setup-pending-head">
                  <div>
                    <h2>Characters added by the AI</h2>
                    <p>These characters were suggested for your story. Choose whether to include them.</p>
                  </div>
                  <span>{setup.pending.length}</span>
                </div>
                <div className="setup-character-list">
                  {setup.pending.map((item) => (
                    <article className="setup-character-card" key={item.key}>
                      <div className="pending-avatar"><Icon name="users" size={18} /></div>
                      <p>{item.label}</p>
                      <div>
                        <button onClick={() => decide(item, false)}>Reject</button>
                        <button className="approve" onClick={() => decide(item, true)}>Approve</button>
                      </div>
                    </article>
                  ))}
                </div>
              </section>
            ) : (
              <div className="review-complete">
                <span><Icon name="check" size={16} /></span>
                You've checked the whole story setup. Ready to prepare the first episode?
              </div>
            )}
            <div className="review-actions">
              <button className="secondary-button" onClick={() => setSetup(null)}>Rewrite</button>
              <button className="primary-button" disabled={setup.pending.length > 0} onClick={startWriting}>
                Start writing <Icon name="arrow" />
              </button>
            </div>
          </div>
        )}
      </section>
    </main>
  );
}

function Toast({ message, onClose }: { message: string; onClose: () => void }) {
  useEffect(() => {
    const timer = setTimeout(onClose, 3500);
    return () => clearTimeout(timer);
  }, [message, onClose]);
  return <div className="toast" role="status">{message}<button onClick={onClose} aria-label="Dismiss notification">×</button></div>;
}

function RelationshipGraph({ workId, episode, version }: { workId: string; episode: number; version: number }) {
  const [nodes, setNodes] = useState<GraphNode[]>(USE_MOCK ? baseNodes : []);
  const [edges, setEdges] = useState<GraphEdge[]>(USE_MOCK ? baseEdges : []);
  const [selected, setSelected] = useState<GraphNode | null>(null);
  const [summary, setSummary] = useState("");

  useEffect(() => {
    let current = true;
    request<{ nodes: GraphNode[]; edges: GraphEdge[] }>(`/api/works/${workId}/graph?ep=${episode}`, {}, { nodes: baseNodes, edges: baseEdges })
      .then((g) => { if (current) { setNodes(g.nodes); setEdges(g.edges); } })
      .catch(() => {});
    return () => { current = false; };
  }, [workId, episode, version]);

  // Leads sit on a small inner ring, everyone else on an outer ring (supporting before minor), so ties to the leads stay short
  const positions = useMemo(() => {
    const ring = (list: GraphNode[], r: number, offset: number, wide = 1.15) => list.map((n, i) => {
      const a = (i / list.length) * Math.PI * 2 - Math.PI / 2 + offset;
      return [n.key, [260 + r * wide * Math.cos(a), 225 + r * Math.sin(a)] as [number, number]];
    });
    const leads = nodes.filter((n) => n.tier_label === "Lead");
    const rest = [...nodes.filter((n) => n.tier_label === "Supporting"), ...nodes.filter((n) => n.tier_label !== "Lead" && n.tier_label !== "Supporting")];
    if (!rest.length) return Object.fromEntries(ring(leads, leads.length > 1 ? 120 : 0, 0));
    const clearance = (off: number) => Math.min(...rest.map((_, i) => Math.abs(Math.cos((i / rest.length) * Math.PI * 2 + off))));
    const offset = [0, Math.PI / rest.length].reduce((a, b) => (clearance(b) > clearance(a) ? b : a));
    return Object.fromEntries([...ring(leads, leads.length > 1 ? 86 : 0, Math.PI / 2), ...ring(rest, 196, offset, 1.28)]);
  }, [nodes]);
  const nodeColor = (tier: string) => tier === "Lead" ? "#455f56" : tier === "Supporting" ? "#b27658" : "#8e938e";
  const radius = (tier: string) => tier === "Lead" ? 31 : tier === "Supporting" ? 25 : 20;

  async function selectNode(node: GraphNode) {
    setSelected(node);
    const descriptions: Record<string, string> = {
      "Seo-yun Han": "A cool-headed scribe who turns crises into chances. She rarely backs down when the truth is at stake.",
      "Do-gyeom Kang": "A northern duke who hides an old purpose behind a light smile. He is waiting to see what Seo-yun will choose.",
      "Tae-ha Yu": "A young knight who follows the royal command but wavers between right and wrong.",
      "Yeon-hwa": "A maid who holds the key to the vanished truth. No one can tell yet whose side she is on.",
      "Chamberlain Kim": "Someone who knows the palace's rumors and secret passages better than anyone.",
    };
    try {
      const data = await request<{ summary: string }>(
        `/api/works/${workId}/characters/${encodeURIComponent(node.name)}?ep=${episode}`,
        {},
        { summary: descriptions[node.name] },
      );
      setSummary(data.summary);
    } catch (error) {
      setSummary(error instanceof Error ? error.message : OFFLINE);
    }
  }

  // Fit the map to what is actually drawn (circles and every name), so long names at the edges are never cut and no space is wasted.
  const svgRef = useRef<SVGSVGElement>(null);
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const b = svg.getBBox();
    if (b.width && b.height) svg.setAttribute("viewBox", `${b.x - 8} ${b.y - 8} ${b.width + 16} ${b.height + 16}`);
  });

  if (!nodes.length) return <div className="graph-wrap"><p className="person-card">No characters have been added yet.</p></div>;

  return (
    <div className="graph-wrap">
      <svg ref={svgRef} viewBox="0 0 520 460" overflow="visible" role="img" aria-label={`Relationship map for episode ${episode}`}>
        {edges.filter((edge) => positions[edge.from] && positions[edge.to]).map((edge) => {
          const [x1, y1] = positions[edge.from];
          const [x2, y2] = positions[edge.to];
          return <line key={`${edge.from}-${edge.to}`} x1={x1} y1={y1} x2={x2} y2={y2} className="graph-line" />;
        })}
        {nodes.map((node) => {
          const [x, y] = positions[node.key];
          return <g key={node.key} className="graph-node" opacity={node.status_label ? 0.45 : 1} onClick={() => selectNode(node)} role="button" tabIndex={0}><circle cx={x} cy={y} r={radius(node.tier_label) + (selected?.key === node.key ? 4 : 0)} fill={selected?.key === node.key ? "#fff" : nodeColor(node.tier_label)} stroke={nodeColor(node.tier_label)} strokeWidth={selected?.key === node.key ? 3 : 1} /><text x={x} y={y + 4} fill={selected?.key === node.key ? nodeColor(node.tier_label) : "white"} className="node-initials">{node.name.split(/[\s-]+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("")}</text><text x={x} y={y + radius(node.tier_label) + 17} className="node-name">{node.name}</text></g>;
        })}
        {edges.filter((edge) => positions[edge.from] && positions[edge.to]).map((edge) => {
          const [x1, y1] = positions[edge.from];
          const [x2, y2] = positions[edge.to];
          return <g key={`label-${edge.from}-${edge.to}`}><rect x={(x1 + x2) / 2 - Math.max(54, edge.label.length * 6.4 + 14) / 2} y={(y1 + y2) / 2 - 10} width={Math.max(54, edge.label.length * 6.4 + 14)} height="20" rx="10" className="edge-label-bg" /><text x={(x1 + x2) / 2} y={(y1 + y2) / 2 + 4} className="edge-label">{edge.label}</text></g>;
        })}
      </svg>
      {selected && <div className="person-card"><div><strong>{selected.name}</strong><span>{selected.tier_label}{selected.status_label ? ` · ${selected.status_label}` : ""}</span></div><p style={{ whiteSpace: "pre-line" }}>{summary}</p></div>}
    </div>
  );
}

// Episode text is plain prose; show *italic* runs as italics and a lone ---, *** or * * * line as a scene break
function renderEpisode(text: string) {
  return text.split("\n").filter((line) => line.trim()).map((line, index) =>
    /^\s*(-{3,}|\*{3,}|(\*\s){2,}\*)\s*$/.test(line)
      ? <p key={index} className="scene-break" aria-hidden="true">* * *</p>
      : <p key={index}>{line.split(/(\*[^*]+\*)/).map((part, i) => /^\*[^*]+\*$/.test(part) ? <em key={i}>{part.slice(1, -1)}</em> : part)}</p>);
}

function Studio({ workId, title, target }: { workId: string; title: string; target: number }) {
  const [episodes, setEpisodes] = useState<Episode[]>(USE_MOCK ? mockEpisodes : []);
  const [selectedEpisode, setSelectedEpisode] = useState(0);
  const [graphEpisode, setGraphEpisode] = useState(0);
  const [graphVersion, setGraphVersion] = useState(0);
  const [options, setOptions] = useState<Option[]>([]);
  const [nextEp, setNextEp] = useState(1);
  const [selectedOption, setSelectedOption] = useState<number | null>(null);
  const [custom, setCustom] = useState("");
  const [phase, setPhase] = useState<"idle" | "planning" | "writing" | "checking" | "revising" | "recording" | "done">("idle");
  const [text, setText] = useState("");
  const [summary, setSummary] = useState("");
  const [checks, setChecks] = useState<string[]>([]);
  const [pending, setPending] = useState<Pending[]>([]);
  const [toast, setToast] = useState("");
  const [mobilePanel, setMobilePanel] = useState<"episodes" | "writing" | "relations">("writing");
  const lastEp = episodes.length ? Math.max(...episodes.map((item) => item.ep)) : 0;

  useEffect(() => {
    request<{ last_ep: number; episodes: Episode[] }>(`/api/works/${workId}`, {}, { last_ep: 12, episodes: [...mockEpisodes].reverse() })
      .then((d) => {
        setEpisodes([...d.episodes].reverse());
        setSelectedEpisode(d.last_ep);
        setGraphEpisode(d.last_ep);
        setNextEp(d.last_ep + 1);
      })
      .catch((error) => setToast(error instanceof Error ? error.message : OFFLINE));
  }, [workId]);

  async function prepare() {
    setPhase("planning");
    try {
      const data = await request<{ ep: number; options: Option[] }>(
        `/api/works/${workId}/plan`,
        { method: "POST" },
        { ep: lastEp + 1, options: mockOptions },
      );
      setOptions(data.options);
      setNextEp(data.ep);
      setSelectedOption(null);
      setCustom("");
    } catch (error) {
      setToast(error instanceof Error ? error.message : "Couldn't prepare the next episode.");
    }
    setPhase("idle");
  }

  async function writeEpisode() {
    if (selectedOption === null && !custom.trim()) return setToast("Please choose a story direction.");
    type Result = { ep: number; text: string; summary: string; checks: string[]; pending: Pending[] };
    // send the picked direction itself: on serverless hosting the next request may reach a server that never saw the options
    const picked = selectedOption !== null ? options[selectedOption] : null;
    const body = { ep: nextEp, custom: picked ? `${picked.title}: ${picked.summary}` : custom };
    setPhase("writing");
    setText("");
    try {
      let data: Result | null = null;
      if (USE_MOCK) {
        data = await request<Result>(`/api/works/${workId}/episodes`, { method: "POST", body: JSON.stringify(body) },
          { ep: nextEp, text: mockText, summary: "Seo-yun found a dead man's name in the royal ledger and resolved to make the truth public.", checks: [], pending: [] });
      } else {
        // Append the text to the screen as it is written; switch the display once recording begins
        await streamPost(`/api/works/${workId}/episodes/stream`, body, (event) => {
          if (event.type === "text") setText((current) => current + event.delta);
          else if (event.type === "phase") { if (event.phase === "revising") setText(""); setPhase(event.phase); }
          else if (event.type === "done") data = event;
          else if (event.type === "error") throw new ApiMessageError(event.summary);
        });
      }
      if (!data) throw new ApiMessageError(OFFLINE);
      const result: Result = data;
      setText(result.text);
      setSummary(result.summary);
      setChecks(result.checks);
      setPending(result.pending);
      setSelectedEpisode(result.ep);
      setGraphEpisode(result.ep);
      setEpisodes((current) => [{ ep: result.ep, summary: result.summary.split("\n")[0] }, ...current.filter((item) => item.ep !== result.ep)]);
      // the result only carries the recording notice; the list needs the stored one-line summary
      request<{ episodes: Episode[] }>(`/api/works/${workId}`, {}, { episodes: [] })
        .then((d) => { if (d.episodes.length) setEpisodes([...d.episodes].reverse()); })
        .catch(() => {});
      setGraphVersion((v) => v + 1);
      setOptions([]);
      setNextEp(result.ep + 1);
      setPhase("done");
    } catch (error) {
      setPhase("idle");
      setToast(error instanceof Error ? error.message : "Couldn't finish the manuscript.");
    }
  }

  async function loadEpisode(ep: number) {
    setSelectedEpisode(ep);
    setMobilePanel("writing");
    const episode = episodes.find((item) => item.ep === ep);
    try {
      const data = await request<{ text: string; summary: string }>(
        `/api/works/${workId}/episodes/${ep}`,
        {},
        { text: mockText, summary: episode?.summary || summary },
      );
      setText(data.text);
      setSummary(data.summary);
      setChecks([]);
      setPending([]);
      setGraphEpisode(ep);
      setPhase("done");
    } catch (error) {
      setToast(error instanceof Error ? error.message : "Couldn't load the manuscript.");
    }
  }

  async function decide(item: Pending, approve: boolean) {
    try {
      const data = await request<{ summary: string }>(
        `/api/works/${workId}/pending/${item.key}`,
        { method: "POST", body: JSON.stringify({ approve }) },
        { summary: approve ? "Confirmed as the author's setting." : "Removed from the suggestions." },
      );
      setPending((current) => current.filter((pendingItem) => pendingItem.key !== item.key));
      setGraphVersion((v) => v + 1);
      setToast(data.summary);
    } catch (error) {
      setToast(error instanceof Error ? error.message : "Couldn't process that.");
    }
  }

  const selectedSummary = useMemo(() => episodes.find((item) => item.ep === selectedEpisode)?.summary, [episodes, selectedEpisode]);
  const inProgress = ["writing", "checking", "revising", "recording"].includes(phase);
  const words = text.trim() ? text.trim().split(/\s+/).length : 0;
  const panelRef = useRef<HTMLElement>(null);
  useEffect(() => {
    // follow the newest line while the episode streams in, unless the reader has scrolled up
    const el = panelRef.current;
    if (el && (phase === "writing" || phase === "revising") && el.scrollHeight - el.scrollTop - el.clientHeight < 400) el.scrollTop = el.scrollHeight;
  }, [text, phase]);

  return (
    <div className="studio-shell">
      {toast && <Toast message={toast} onClose={() => setToast("")} />}
      <header className="topbar">
        <div className="brand-mark"><Icon name="pen" size={16} /></div>
        <div className="topbar-title"><strong>{title}</strong><span>{lastEp} / {target} episodes</span></div>
        <div className="save-state"><span /><span>All changes saved</span></div>
        <button className="new-story" onClick={() => {
          if (!confirm("Start a new story? You won't be able to come back to this one from this browser.")) return;
          localStorage.removeItem("gongdong-work");
          location.reload();
        }}>New story</button>
      </header>
      <nav className="mobile-tabs">
        <button className={mobilePanel === "episodes" ? "active" : ""} onClick={() => setMobilePanel("episodes")}>Episodes</button>
        <button className={mobilePanel === "writing" ? "active" : ""} onClick={() => setMobilePanel("writing")}>Writing</button>
        <button className={mobilePanel === "relations" ? "active" : ""} onClick={() => setMobilePanel("relations")}>Relationships</button>
      </nav>
      <div className="three-columns">
        <aside className={`episode-sidebar ${mobilePanel === "episodes" ? "mobile-active" : ""}`}>
          <div className="sidebar-head">
            <p>Serial progress</p>
            <div><strong>{lastEp}</strong><span> / {target} episodes</span></div>
            <div className="progress-track"><i style={{ width: `${lastEp / target * 100}%` }} /></div>
          </div>
          <div className="episode-list-head"><span>Episodes</span><span>Newest first</span></div>
          <div className="episode-list">
            {episodes.map((episode) => <button key={episode.ep} className={selectedEpisode === episode.ep ? "selected" : ""} onClick={() => loadEpisode(episode.ep)}><span className="ep-number">Ep. {episode.ep}</span><span className="ep-summary">{episode.summary}</span></button>)}
          </div>
        </aside>

        <main ref={panelRef} className={`writing-panel ${mobilePanel === "writing" ? "mobile-active" : ""}`}>
          <div className="writing-inner">
            <div className="section-heading"><div><p className="eyebrow">{options.length && phase === "idle" ? "Choose a direction" : phase === "idle" || inProgress ? `Episode ${nextEp}` : `Episode ${selectedEpisode}`}</p><h1>{options.length && phase === "idle" ? "How should the next episode go?" : phase === "done" ? "Finished manuscript" : phase === "idle" ? "Up next" : "Writing"}</h1></div>{phase === "done" && <span className="draft-badge">Draft</span>}</div>

            {!options.length && phase !== "done" && (
              <section className="empty-writing">
                <div className="spark-circle"><Icon name="spark" size={25} /></div>
                <h2>Ready to start episode {nextEp}?</h2>
                <p>Based on the characters and events so far,<br />I'll suggest a few directions the story could take.</p>
                <button className="primary-button" onClick={prepare} disabled={phase === "planning"}>{phase === "planning" ? "Creating options" : <>Prepare next episode <Icon name="arrow" /></>}</button>
                <p className="hint">Everything written here continues this story. To start a different one, use New story at the top.</p>
              </section>
            )}

            {options.length > 0 && phase === "idle" && (
              <>
                <div className="option-grid">
                  {options.map((option, index) => <button key={option.title} className={`option-card ${selectedOption === index ? "selected" : ""}`} onClick={() => { setSelectedOption(index); setCustom(""); }}><div className="option-top"><span className={`axis axis-${index}`}>{option.axis_label}</span><span className="select-dot">{selectedOption === index && <i />}</span></div><h2>{option.title}</h2><p>{option.summary}</p>{elementsText(option.new_elements) && <div className="new-elements"><span>New this episode</span>{elementsText(option.new_elements)}</div>}</button>)}
                </div>
                <div className="custom-direction"><label>Write your own</label><textarea value={custom} onChange={(e) => { setCustom(e.target.value); setSelectedOption(null); }} placeholder="Describe the direction you want the next episode of this story to take." rows={3} /></div>
                <div className="action-row"><button className="primary-button" onClick={writeEpisode}>Write it this way <Icon name="arrow" /></button></div>
              </>
            )}

            {inProgress && (
              <section className={`generation-state ${text ? "compact" : ""}`}>
                <div className="generating-orbit"><Icon name="spark" size={24} /></div>
                <h2>{phase === "writing" ? "Writing your story" : phase === "checking" ? "Checking the draft" : phase === "revising" ? "Polishing the draft" : "Recording what happened in this episode"}</h2>
                <p>{phase === "writing" ? `${words} words written. An episode usually takes a little over a minute.` : phase === "checking" ? "Length, style, AI-sounding phrases and the ending get a look before anything is saved." : phase === "revising" ? `The check found something to fix (length, style or the ending). ${words} words rewritten.` : "Sorting out changes to characters, relationships, and props."}</p>
                <div className="steps">
                  {[
                    ["writing", "Writing"],
                    ["checking", "Checking"],
                    ["recording", "Recording"],
                  ].map(([key, label], index) => {
                    const order = { writing: 0, checking: 1, revising: 1, recording: 2 };
                    const current = order[phase as keyof typeof order];
                    return <div className={current > index ? "complete" : current === index ? "current" : ""} key={key}><span>{current > index ? <Icon name="check" size={15} /> : index + 1}</span><strong>{label}</strong></div>;
                  })}
                </div>
              </section>
            )}

            {inProgress && text && (
              <section className="episode-copy" aria-live="polite">{renderEpisode(text)}</section>
            )}

            {phase === "done" && (
              <div className="finished-content">
                <section className="episode-copy">{renderEpisode(text)}</section>
                <section className="created-summary"><div className="summary-icon"><Icon name="spark" /></div><div><h3>What happened in this episode</h3><p style={{ whiteSpace: "pre-line" }}>{summary}</p></div></section>
                {checks.length > 0 && <section className="checks-box"><h3><span>!</span> Please check</h3><ul>{checks.map((check) => <li key={check}>{check}</li>)}</ul></section>}
                {pending.length > 0 && <section className="pending-box"><div className="pending-head"><div><h3>Waiting for approval</h3><p>These won't be added to your story setup until you confirm them.</p></div><span>{pending.length}</span></div>{pending.map((item) => <div className="pending-item" key={item.key}><div className="pending-avatar"><Icon name="users" size={17} /></div><p>{item.label}</p><div><button onClick={() => decide(item, false)}>Reject</button><button className="approve" onClick={() => decide(item, true)}>Approve</button></div></div>)}</section>}
                <div className="action-row"><button className="primary-button" onClick={prepare} disabled={phase !== "done"}>Prepare episode {nextEp} <Icon name="arrow" /></button></div>
              </div>
            )}
          </div>
        </main>

        <aside className={`relation-panel ${mobilePanel === "relations" ? "mobile-active" : ""}`}>
          <div className="relation-head"><div><p>Relationships</p><span>{graphEpisode ? `As of episode ${graphEpisode}` : "Before the serial starts"}</span></div><Icon name="users" size={19} /></div>
          <RelationshipGraph workId={workId} episode={graphEpisode} version={graphVersion} />
          <div className="graph-legend"><span><i className="lead" />Lead</span><span><i className="support" />Supporting</span><span><i className="minor" />Minor</span></div>
          <div className="timeline-control"><div><span>{lastEp ? "Ep. 1" : "Start"}</span><strong>{graphEpisode ? `Episode ${graphEpisode}` : "Not started"}</strong><span>Ep. {lastEp}</span></div><input type="range" min={lastEp ? 1 : 0} disabled={!lastEp} max={Math.max(lastEp, 1)} value={graphEpisode} onChange={(e) => setGraphEpisode(Number(e.target.value))} /><p>Move the slider to see how relationships change from episode to episode.</p></div>
        </aside>
      </div>
    </div>
  );
}

export default function App() {
  const saved = localStorage.getItem("gongdong-work");
  const parsed = saved ? JSON.parse(saved) : null;
  const [work, setWork] = useState<Work | null>(parsed?.id ? parsed : null);
  if (!work) return <CreateWork onCreated={setWork} />;
  return <Studio workId={work.id} title={work.title} target={work.target} />;
}
