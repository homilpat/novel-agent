import { FormEvent, useEffect, useMemo, useState } from "react";

const API_BASE = "";
// 가짜 데이터는 서버 없이 화면만 볼 때(VITE_USE_MOCK=1)만 쓴다. 실제 화면에서 서버가 안 되면 오류 문장을 보여 준다.
const USE_MOCK = import.meta.env.VITE_USE_MOCK === "1";
const OFFLINE = "서버에 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요.";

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
    axis_label: "사이다",
    title: "숨겨둔 패를 꺼내다",
    summary:
      "서윤이 모두가 보는 앞에서 장부의 모순을 짚어내며 판세를 뒤집습니다.",
    new_elements: "왕실 비밀 장부 · 검은 인장",
  },
  {
    axis_label: "긴장 축적",
    title: "폭풍 전의 저녁 식사",
    summary:
      "서로의 속내를 숨긴 채 한 식탁에 앉습니다. 평온한 대화 아래 의심이 짙어집니다.",
    new_elements: "수상한 초대장 · 빈 의자",
  },
  {
    axis_label: "관계",
    title: "믿음의 값을 묻다",
    summary:
      "도겸은 서윤을 돕는 대신 단 하나의 약속을 요구합니다. 두 사람의 거리가 달라집니다.",
    new_elements: "어린 시절의 약속",
  },
  {
    axis_label: "떡밥 회수",
    title: "붉은 매듭의 주인",
    summary:
      "첫 화에 등장했던 붉은 매듭이 실종된 시녀와 연결되어 있음이 드러납니다.",
    new_elements: "시녀 연화 · 지하 회랑",
  },
];

const mockEpisodes: Episode[] = [
  { ep: 12, summary: "서윤은 밤의 서고에서 왕실 장부를 손에 넣었다." },
  { ep: 11, summary: "도겸이 추격대를 따돌리고 서윤에게 뜻밖의 제안을 건넸다." },
  { ep: 10, summary: "가면무도회에서 붉은 매듭의 문양이 다시 발견되었다." },
  { ep: 9, summary: "서윤은 북부 상단의 이중 장부가 존재한다는 것을 알아냈다." },
  { ep: 8, summary: "태하는 서윤의 정체를 의심하면서도 추적을 멈추었다." },
  { ep: 7, summary: "낡은 편지 속 암호가 왕궁의 별자리와 이어졌다." },
  { ep: 6, summary: "도겸의 도움으로 서윤은 금지된 서고에 잠입했다." },
];

const mockText = `비는 자정이 넘어서야 그쳤다.

서윤은 젖은 창틀에 손끝을 얹었다. 정원 끝, 등불 하나가 약속처럼 세 번 깜빡였다.

“늦었군요.”

돌아보지 않아도 누구인지 알 수 있었다. 도겸은 늘 인기척보다 먼저 차가운 솔 향을 데리고 왔다.

그가 탁자 위에 낡은 장부를 내려놓았다. 검은 표지 한가운데, 왕실의 것이 아닌 인장이 찍혀 있었다.

서윤은 첫 장을 펼쳤다. 익숙한 이름들 사이로 이미 죽은 사람의 이름이 선명했다.

“이걸 어디서 찾았죠?”

도겸은 대답 대신 창밖을 바라보았다.

“그보다 먼저 정해야 할 게 있습니다. 이 이름을 세상에 내놓을 건지.”

침묵이 길어졌다. 서윤은 장부를 덮지 않았다.

“내놓을 거예요. 이번에는, 누구도 모른 척하지 못하게.”`;

const baseNodes: GraphNode[] = [
  { key: "seoyun", name: "한서윤", tier_label: "주연" },
  { key: "dogyeom", name: "강도겸", tier_label: "주연" },
  { key: "taeha", name: "유태하", tier_label: "조연" },
  { key: "yeonhwa", name: "연화", tier_label: "조연" },
  { key: "chamberlain", name: "김 내관", tier_label: "단역" },
];

const baseEdges: GraphEdge[] = [
  { from: "seoyun", to: "dogyeom", label: "위태로운 공조" },
  { from: "seoyun", to: "taeha", label: "경계" },
  { from: "dogyeom", to: "taeha", label: "오랜 악연" },
  { from: "seoyun", to: "yeonhwa", label: "단서 추적" },
  { from: "yeonhwa", to: "chamberlain", label: "숨긴 거래" },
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

// 서버가 흘려보내는 진행 상황(server-sent events)을 받는다. 마지막은 done 또는 error.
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
    if (!text.trim()) return setToast("쓰고 싶은 이야기를 적어 주세요.");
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
            "죽음을 되돌린 서기관 한서윤이 능청스러운 조력자 강도겸과 함께 왕실의 비밀을 추적하는 100화 로맨스 판타지로 정리했어요.",
          pending: [
            { key: "taeha", label: "왕실 기사이자 서윤을 의심하는 조연 ‘유태하’" },
            { key: "yeonhwa", label: "실종 사건의 단서를 쥔 시녀 ‘연화’" },
          ],
        },
      );
      const firstSentence = text.split(/[.!?。]/)[0].trim();
      const targetMatch = text.match(/(\d+)\s*화/);
      setSetup({
        workId: work.work_id,
        summary: work.summary,
        pending: work.pending || [],
        title: work.title || firstSentence || "새 작품",
        target: work.target_eps || (targetMatch ? Number(targetMatch[1]) : 100),
      });
    } catch (error) {
      setToast(error instanceof Error ? error.message : "작품을 만들지 못했어요.");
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
        { summary: approve ? "인물을 작품 설정에 추가했어요." : "인물 제안을 제외했어요." },
      );
      setSetup({
        ...setup,
        pending: setup.pending.filter((pendingItem) => pendingItem.key !== item.key),
      });
      setToast(result.summary);
    } catch (error) {
      setToast(error instanceof Error ? error.message : "인물 제안을 처리하지 못했어요.");
    }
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
      <div className="create-brand"><span><Icon name="pen" size={17} /></span> 공동작가 에이전트</div>
      <section className={`create-card ${setup ? "reviewing" : ""}`}>
        <header>
          <p className="eyebrow">새 연재 시작하기</p>
          <h1>{setup ? "이렇게 이야기를 정리했어요" : "어떤 이야기를 함께 쓸까요?"}</h1>
          {!setup && (
            <p>
              쓰고 싶은 이야기를 편하게 적어 주세요. 제목, 분량, 주인공 성격이나
              말투처럼 생각나는 것만 적어도 돼요. 필요한 인물은 AI가 채워 드려요.
            </p>
          )}
        </header>
        {!setup ? (
          <form onSubmit={submit}>
            <div className="story-input-wrap">
              <textarea
                aria-label="쓰고 싶은 이야기"
                value={text}
                onChange={(event) => setText(event.target.value)}
                placeholder="달이 잠든 궁전. 로판 100화쯤. 죽음을 되돌린 서기관 한서윤이 왕실 비밀을 밝히는 이야기. 서윤은 냉철한데 약자한테는 다정하고, 강도겸은 능청스러운 조력자."
                rows={9}
                disabled={loading}
              />
              <span>{text.length}자</span>
            </div>
            {loading && (
              <div className="setup-loading" role="status">
                <span className="loading-spark"><Icon name="spark" size={18} /></span>
                <div>
                  <strong>이야기를 정리하는 중</strong>
                  <p>인물과 세계관을 살펴보고 있어요. 10~20초 정도 걸릴 수 있어요.</p>
                </div>
              </div>
            )}
            <div className="create-footer">
              <p><Icon name="spark" size={14} /> AI가 쓴 글과 기록은 작가가 확인한 뒤 확정돼요.</p>
              <button className="primary-button" disabled={loading || !text.trim()}>
                {loading ? "이야기를 정리하는 중" : "작품 만들기"}
                {!loading && <Icon name="arrow" />}
              </button>
            </div>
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
                    <h2>AI가 추가한 인물</h2>
                    <p>이야기에 필요한 인물을 제안했어요. 작품에 넣을지 선택해 주세요.</p>
                  </div>
                  <span>{setup.pending.length}명</span>
                </div>
                <div className="setup-character-list">
                  {setup.pending.map((item) => (
                    <article className="setup-character-card" key={item.key}>
                      <div className="pending-avatar"><Icon name="users" size={18} /></div>
                      <p>{item.label}</p>
                      <div>
                        <button onClick={() => decide(item, false)}>거절</button>
                        <button className="approve" onClick={() => decide(item, true)}>승인</button>
                      </div>
                    </article>
                  ))}
                </div>
              </section>
            ) : (
              <div className="review-complete">
                <span><Icon name="check" size={16} /></span>
                작품 설정을 모두 확인했어요. 이제 첫 화를 준비해 볼까요?
              </div>
            )}
            <div className="review-actions">
              <button className="secondary-button" onClick={() => setSetup(null)}>다시 적기</button>
              <button className="primary-button" disabled={setup.pending.length > 0} onClick={startWriting}>
                집필 시작 <Icon name="arrow" />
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
  return <div className="toast" role="status">{message}<button onClick={onClose} aria-label="알림 닫기">×</button></div>;
}

function RelationshipGraph({ workId, episode, version }: { workId: string; episode: number; version: number }) {
  const [nodes, setNodes] = useState<GraphNode[]>(USE_MOCK ? baseNodes : []);
  const [edges, setEdges] = useState<GraphEdge[]>(USE_MOCK ? baseEdges : []);
  const [selected, setSelected] = useState<GraphNode | null>(null);
  const [summary, setSummary] = useState("");

  useEffect(() => {
    request<{ nodes: GraphNode[]; edges: GraphEdge[] }>(`/api/works/${workId}/graph?ep=${episode}`, {}, { nodes: baseNodes, edges: baseEdges })
      .then((g) => { setNodes(g.nodes); setEdges(g.edges); })
      .catch(() => {});
  }, [workId, episode, version]);

  // 주연을 앞에 두고 원 위에 고르게 놓는다
  const positions = useMemo(() => {
    const order = ["주연", "조연", "단역"];
    const sorted = [...nodes].sort((a, b) => order.indexOf(a.tier_label) - order.indexOf(b.tier_label));
    const r = sorted.length > 1 ? 125 : 0;
    return Object.fromEntries(sorted.map((n, i) => {
      const a = (i / sorted.length) * Math.PI * 2 - Math.PI / 2;
      return [n.key, [210 + r * Math.cos(a), 170 + r * Math.sin(a)] as [number, number]];
    }));
  }, [nodes]);
  const nodeColor = (tier: string) => tier === "주연" ? "#455f56" : tier === "조연" ? "#b27658" : "#8e938e";
  const radius = (tier: string) => tier === "주연" ? 28 : tier === "조연" ? 22 : 17;

  async function selectNode(node: GraphNode) {
    setSelected(node);
    const descriptions: Record<string, string> = {
      한서윤: "위기를 기회로 바꾸는 냉철한 서기관. 진실 앞에서는 좀처럼 물러서지 않는다.",
      강도겸: "가벼운 웃음 뒤에 오래된 목적을 숨긴 북부의 공작. 서윤의 선택을 기다리고 있다.",
      유태하: "왕실의 명을 따르지만 옳고 그름 사이에서 흔들리는 젊은 기사.",
      연화: "사라진 진실의 열쇠를 쥔 시녀. 아직 누구의 편인지 알 수 없다.",
      "김 내관": "궁의 소문과 비밀 통로를 누구보다 많이 아는 인물.",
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

  if (!nodes.length) return <div className="graph-wrap"><p className="person-card">아직 등록된 인물이 없어요.</p></div>;

  return (
    <div className="graph-wrap">
      <svg viewBox="0 0 420 340" role="img" aria-label={`${episode}화 인물 관계도`}>
        {edges.filter((edge) => positions[edge.from] && positions[edge.to]).map((edge) => {
          const [x1, y1] = positions[edge.from];
          const [x2, y2] = positions[edge.to];
          return <g key={`${edge.from}-${edge.to}`}><line x1={x1} y1={y1} x2={x2} y2={y2} className="graph-line" /><rect x={(x1 + x2) / 2 - 27} y={(y1 + y2) / 2 - 9} width="54" height="18" rx="9" className="edge-label-bg" /><text x={(x1 + x2) / 2} y={(y1 + y2) / 2 + 3} className="edge-label">{edge.label}</text></g>;
        })}
        {nodes.map((node) => {
          const [x, y] = positions[node.key];
          return <g key={node.key} className="graph-node" opacity={node.status_label ? 0.45 : 1} onClick={() => selectNode(node)} role="button" tabIndex={0}><circle cx={x} cy={y} r={radius(node.tier_label) + (selected?.key === node.key ? 4 : 0)} fill={selected?.key === node.key ? "#fff" : nodeColor(node.tier_label)} stroke={nodeColor(node.tier_label)} strokeWidth={selected?.key === node.key ? 3 : 1} /><text x={x} y={y + 4} fill={selected?.key === node.key ? nodeColor(node.tier_label) : "white"} className="node-name">{node.name}</text></g>;
        })}
      </svg>
      {selected && <div className="person-card"><div><strong>{selected.name}</strong><span>{selected.tier_label}{selected.status_label ? ` · ${selected.status_label}` : ""}</span></div><p style={{ whiteSpace: "pre-line" }}>{summary}</p></div>}
    </div>
  );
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
  const [phase, setPhase] = useState<"idle" | "planning" | "writing" | "recording" | "done">("idle");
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
      setToast(error instanceof Error ? error.message : "다음 화를 준비하지 못했어요.");
    }
    setPhase("idle");
  }

  async function writeEpisode() {
    if (selectedOption === null && !custom.trim()) return setToast("이야기 방향을 하나 선택해 주세요.");
    type Result = { ep: number; text: string; summary: string; checks: string[]; pending: Pending[] };
    const body = selectedOption !== null ? { ep: nextEp, option_index: selectedOption } : { ep: nextEp, custom };
    setPhase("writing");
    setText("");
    try {
      let data: Result | null = null;
      if (USE_MOCK) {
        data = await request<Result>(`/api/works/${workId}/episodes`, { method: "POST", body: JSON.stringify(body) },
          { ep: nextEp, text: mockText, summary: "왕실 장부에서 죽은 사람의 이름을 발견한 서윤이 진실을 공개하기로 결심했다.", checks: [], pending: [] });
      } else {
        // 본문은 써지는 대로 화면에 붙이고, 기록 단계로 넘어가면 표시를 바꾼다
        await streamPost(`/api/works/${workId}/episodes/stream`, body, (event) => {
          if (event.type === "text") setText((current) => current + event.delta);
          else if (event.type === "phase") setPhase(event.phase);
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
      setGraphVersion((v) => v + 1);
      setOptions([]);
      setNextEp(result.ep + 1);
      setPhase("done");
    } catch (error) {
      setPhase("idle");
      setToast(error instanceof Error ? error.message : "원고를 완성하지 못했어요.");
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
      setToast(error instanceof Error ? error.message : "원고를 불러오지 못했어요.");
    }
  }

  async function decide(item: Pending, approve: boolean) {
    try {
      const data = await request<{ summary: string }>(
        `/api/works/${workId}/pending/${item.key}`,
        { method: "POST", body: JSON.stringify({ approve }) },
        { summary: approve ? "작가의 설정으로 확정했어요." : "제안에서 제외했어요." },
      );
      setPending((current) => current.filter((pendingItem) => pendingItem.key !== item.key));
      setGraphVersion((v) => v + 1);
      setToast(data.summary);
    } catch (error) {
      setToast(error instanceof Error ? error.message : "처리하지 못했어요.");
    }
  }

  const selectedSummary = useMemo(() => episodes.find((item) => item.ep === selectedEpisode)?.summary, [episodes, selectedEpisode]);
  const inProgress = ["writing", "recording"].includes(phase);

  return (
    <div className="studio-shell">
      {toast && <Toast message={toast} onClose={() => setToast("")} />}
      <header className="topbar">
        <div className="brand-mark"><Icon name="pen" size={16} /></div>
        <div className="topbar-title"><strong>{title}</strong><span>{lastEp} / {target}화</span></div>
        <div className="save-state"><span /><span>모든 변경사항 저장됨</span></div>
      </header>
      <nav className="mobile-tabs">
        <button className={mobilePanel === "episodes" ? "active" : ""} onClick={() => setMobilePanel("episodes")}>화 목록</button>
        <button className={mobilePanel === "writing" ? "active" : ""} onClick={() => setMobilePanel("writing")}>집필 흐름</button>
        <button className={mobilePanel === "relations" ? "active" : ""} onClick={() => setMobilePanel("relations")}>인물 관계</button>
      </nav>
      <div className="three-columns">
        <aside className={`episode-sidebar ${mobilePanel === "episodes" ? "mobile-active" : ""}`}>
          <div className="sidebar-head">
            <p>연재 진행</p>
            <div><strong>{lastEp}</strong><span> / {target}화</span></div>
            <div className="progress-track"><i style={{ width: `${lastEp / target * 100}%` }} /></div>
          </div>
          <div className="episode-list-head"><span>화 목록</span><span>최신순</span></div>
          <div className="episode-list">
            {episodes.map((episode) => <button key={episode.ep} className={selectedEpisode === episode.ep ? "selected" : ""} onClick={() => loadEpisode(episode.ep)}><span className="ep-number">{episode.ep}화</span><span className="ep-summary">{episode.summary}</span></button>)}
          </div>
        </aside>

        <main className={`writing-panel ${mobilePanel === "writing" ? "mobile-active" : ""}`}>
          <div className="writing-inner">
            <div className="section-heading"><div><p className="eyebrow">{options.length && phase === "idle" ? "이야기 방향 선택" : `${selectedEpisode}화`}</p><h1>{options.length && phase === "idle" ? "다음 화는 어떻게 이어갈까요?" : phase === "done" ? "완성된 원고" : "집필 흐름"}</h1></div>{phase === "done" && <span className="draft-badge">초안</span>}</div>

            {!options.length && phase !== "done" && (
              <section className="empty-writing">
                <div className="spark-circle"><Icon name="spark" size={25} /></div>
                <h2>{nextEp}화의 이야기를 시작해 볼까요?</h2>
                <p>지금까지의 인물과 사건을 바탕으로<br />이어질 방향을 몇 가지 제안해 드릴게요.</p>
                <button className="primary-button" onClick={prepare} disabled={phase === "planning"}>{phase === "planning" ? "선택지를 만드는 중" : <>다음 화 준비 <Icon name="arrow" /></>}</button>
              </section>
            )}

            {options.length > 0 && phase === "idle" && (
              <>
                <div className="option-grid">
                  {options.map((option, index) => <button key={option.title} className={`option-card ${selectedOption === index ? "selected" : ""}`} onClick={() => { setSelectedOption(index); setCustom(""); }}><div className="option-top"><span className={`axis axis-${index}`}>{option.axis_label}</span><span className="select-dot">{selectedOption === index && <i />}</span></div><h2>{option.title}</h2><p>{option.summary}</p>{elementsText(option.new_elements) && <div className="new-elements"><span>새로 등장</span>{elementsText(option.new_elements)}</div>}</button>)}
                </div>
                <div className="custom-direction"><label>직접 입력</label><textarea value={custom} onChange={(e) => { setCustom(e.target.value); setSelectedOption(null); }} placeholder="원하는 다음 화의 방향을 자유롭게 적어주세요." rows={3} /></div>
                <div className="action-row"><button className="primary-button" onClick={writeEpisode}>이 방향으로 집필하기 <Icon name="arrow" /></button></div>
              </>
            )}

            {inProgress && (
              <section className="generation-state">
                <div className="generating-orbit"><Icon name="spark" size={24} /></div>
                <h2>{phase === "writing" ? "이야기를 쓰고 있어요" : "이번 화에서 생긴 일을 기록하고 있어요"}</h2>
                <p>{phase === "writing" ? `${text.length.toLocaleString()}자 썼어요. 한 화는 보통 1분 남짓 걸려요.` : "인물, 관계, 소품 변화를 정리하는 중이에요."}</p>
                <div className="steps">
                  {[
                    ["writing", "집필 중"],
                    ["recording", "기록 중"],
                  ].map(([key, label], index) => {
                    const order = { writing: 0, recording: 1 };
                    const current = order[phase as keyof typeof order];
                    return <div className={current > index ? "complete" : current === index ? "current" : ""} key={key}><span>{current > index ? <Icon name="check" size={15} /> : index + 1}</span><strong>{label}</strong></div>;
                  })}
                </div>
              </section>
            )}

            {inProgress && text && (
              <section className="episode-copy" aria-live="polite">{text.split("\n").map((paragraph, index) => paragraph ? <p key={index}>{paragraph}</p> : <br key={index} />)}</section>
            )}

            {phase === "done" && (
              <div className="finished-content">
                <section className="episode-copy">{text.split("\n").map((paragraph, index) => paragraph ? <p key={index}>{paragraph}</p> : <br key={index} />)}</section>
                <section className="created-summary"><div className="summary-icon"><Icon name="spark" /></div><div><h3>이번 화에서 생긴 것</h3><p style={{ whiteSpace: "pre-line" }}>{summary}</p></div></section>
                {checks.length > 0 && <section className="checks-box"><h3><span>!</span> 확인해 주세요</h3><ul>{checks.map((check) => <li key={check}>{check}</li>)}</ul></section>}
                {pending.length > 0 && <section className="pending-box"><div className="pending-head"><div><h3>승인 대기</h3><p>확정하기 전까지 작품 설정에 반영되지 않아요.</p></div><span>{pending.length}건</span></div>{pending.map((item) => <div className="pending-item" key={item.key}><div className="pending-avatar"><Icon name="users" size={17} /></div><p>{item.label}</p><div><button onClick={() => decide(item, false)}>거절</button><button className="approve" onClick={() => decide(item, true)}>승인</button></div></div>)}</section>}
                <div className="action-row"><button className="primary-button" onClick={prepare} disabled={phase !== "done"}>{nextEp}화 준비 <Icon name="arrow" /></button></div>
              </div>
            )}
          </div>
        </main>

        <aside className={`relation-panel ${mobilePanel === "relations" ? "mobile-active" : ""}`}>
          <div className="relation-head"><div><p>인물 관계</p><span>{graphEpisode ? `${graphEpisode}화 시점` : "연재 시작 전"}</span></div><Icon name="users" size={19} /></div>
          <RelationshipGraph workId={workId} episode={graphEpisode} version={graphVersion} />
          <div className="graph-legend"><span><i className="lead" />주연</span><span><i className="support" />조연</span><span><i className="minor" />단역</span></div>
          <div className="timeline-control"><div><span>{lastEp ? "1화" : "시작"}</span><strong>{graphEpisode ? `${graphEpisode}화` : "시작 전"}</strong><span>{lastEp}화</span></div><input type="range" min={lastEp ? 1 : 0} disabled={!lastEp} max={Math.max(lastEp, 1)} value={graphEpisode} onChange={(e) => setGraphEpisode(Number(e.target.value))} /><p>슬라이더를 움직여 화별 관계 변화를 확인하세요.</p></div>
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
