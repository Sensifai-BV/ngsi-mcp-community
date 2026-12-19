// From FIWARE context to governed AI action: a pinned scroll scene. Context sources on the left
// stream through the Sensifai engine to the capabilities AI hosts receive on the right. Each
// phase changes the landscape behind the canvas and lights the capabilities delivered then.
// Business-edition paths are drawn dashed and labelled: they illustrate the upgrade path and are
// not part of the Community edition.
import {
  Activity,
  BookOpen,
  Cpu,
  Database,
  FileCheck2,
  GitMerge,
  History,
  Network,
  PenLine,
  Radio,
  Scale,
  Search,
  ServerCog,
  ShieldCheck,
  Users,
  Zap,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { cx, useChapters, wrap as wrapCls } from "./parts";

interface FlowNode {
  readonly id: string;
  readonly label: string;
  readonly icon: LucideIcon;
  readonly business?: boolean;
}

// Product names stay untranslated; their descriptions come from flow.node.<id>.
const SOURCES: readonly FlowNode[] = [
  { id: "orionld", label: "Orion-LD", icon: Database },
  { id: "scorpio", label: "Scorpio", icon: Database },
  { id: "stellio", label: "Stellio", icon: Database },
  { id: "orionv2", label: "Orion v2 + QuantumLeap", icon: History },
  { id: "iot", label: "IoT Agents", icon: Cpu },
  { id: "sdm", label: "Smart Data Models", icon: BookOpen },
  { id: "push", label: "Broker push", icon: Radio },
  { id: "opa", label: "OPA · ODRL", icon: Scale, business: true },
];

const OUTPUT_IDS = [
  { id: "query", icon: Search },
  { id: "temporal", icon: Activity },
  { id: "events", icon: Zap },
  { id: "writes", icon: PenLine },
  { id: "approvals", icon: Users, business: true },
  { id: "actuation", icon: ServerCog, business: true },
  { id: "federation", icon: GitMerge, business: true },
  { id: "audit", icon: FileCheck2, business: true },
] as const;

const PHASES = [
  { key: "connect", image: "/media/landing/flow-connect.webp", outputs: ["query", "temporal", "events"] },
  { key: "govern", image: "/media/landing/flow-govern.webp", outputs: ["writes", "approvals", "audit"] },
  { key: "act", image: "/media/landing/flow-act.webp", outputs: ["actuation", "federation"] },
] as const;

const AI_HOSTS = ["Claude", "ChatGPT", "Gemini", "Ollama", "VS Code", "Cursor"];

// Line colours: orange for context sources, teal for delivered capabilities, sky for Business.
const COLORS = { source: "251,146,60", output: "45,212,191", business: "125,211,252" };

export function FlowCanvas() {
  const { t } = useTranslation();
  const OUTPUTS: readonly FlowNode[] = OUTPUT_IDS.map((o) => ({
    id: o.id,
    icon: o.icon,
    business: "business" in o ? o.business : false,
    label: t(`flow.out.${o.id}`),
  }));

  const [section, phase] = useChapters<HTMLElement>(PHASES.length);
  const current = PHASES[phase] ?? PHASES[0];
  const lit = useRef<readonly string[]>(current.outputs);
  lit.current = current.outputs;

  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const engine = useRef<HTMLDivElement>(null);
  const srcGroup = useRef<HTMLDivElement>(null);
  const outGroup = useRef<HTMLDivElement>(null);
  const engineLabel = useRef<HTMLDivElement>(null);
  const nodes = useRef(new Map<string, HTMLElement>());
  const [active, setActive] = useState<string | null>(null);
  const activeRef = useRef<string | null>(null);
  activeRef.current = active;
  const redraw = useRef<() => void>(() => undefined);
  // Leaving one node and entering the next should not flash the default text.
  const clearTimer = useRef<number | undefined>(undefined);
  const enter = (id: string) => {
    window.clearTimeout(clearTimer.current);
    setActive(id);
  };
  const leave = () => {
    window.clearTimeout(clearTimer.current);
    clearTimer.current = window.setTimeout(() => setActive(null), 150);
  };

  useEffect(() => {
    const c = canvas.current;
    const root = wrap.current;
    const ctx = c?.getContext("2d");
    if (!c || !root || !ctx) return;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    type Path = { id: string; business: boolean; out: boolean; p: [number, number][] };
    let paths: Path[] = [];
    let raf = 0;
    let visible = false;
    const t0 = performance.now();
    // Per-path emphasis eases toward its target each frame, so selections fade rather than snap.
    const emph = new Map<string, number>();
    const sel = new Map<string, number>();
    const ease = (m: Map<string, number>, id: string, target: number) => {
      const v = m.get(id) ?? target;
      const next = reduced ? target : v + (target - v) * 0.14;
      const settled = Math.abs(next - target) < 0.002 ? target : next;
      m.set(id, settled);
      return settled;
    };
    const bezier = (a: number[], b: number[], horizontal: boolean): [number, number][] => {
      const [ax = 0, ay = 0] = a;
      const [bx = 0, by = 0] = b;
      const c1 = horizontal ? [(ax + bx) / 2, ay] : [ax, (ay + by) / 2];
      const c2 = horizontal ? [(ax + bx) / 2, by] : [bx, (ay + by) / 2];
      const pts: [number, number][] = [];
      for (let i = 0; i <= 48; i++) {
        const s = i / 48;
        const u = 1 - s;
        pts.push([
          u * u * u * ax + 3 * u * u * s * (c1[0] ?? 0) + 3 * u * s * s * (c2[0] ?? 0) + s * s * s * bx,
          u * u * u * ay + 3 * u * u * s * (c1[1] ?? 0) + 3 * u * s * s * (c2[1] ?? 0) + s * s * s * by,
        ]);
      }
      return pts;
    };

    function layout() {
      if (!c || !root || !ctx || !engine.current) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const r = root.getBoundingClientRect();
      c.width = r.width * dpr;
      c.height = r.height * dpr;
      c.style.width = `${r.width}px`;
      c.style.height = `${r.height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const e = engine.current.getBoundingClientRect();
      const ex = e.left + e.width / 2 - r.left;
      const ey = e.top + e.height / 2 - r.top;
      const rad = Math.min(e.width, e.height) / 2;
      paths = [];
      if (window.innerWidth < 1024) {
        // Stacked layout: one trunk into the engine and one out of it, so no line crosses a node.
        const sg = srcGroup.current?.getBoundingClientRect();
        const og = outGroup.current?.getBoundingClientRect();
        const lb = engineLabel.current?.getBoundingClientRect();
        if (sg && og && lb) {
          paths.push({ id: "trunk-in", business: false, out: false, p: bezier([ex, sg.bottom - r.top + 6], [ex, ey - rad], false) });
          paths.push({ id: "trunk-out", business: false, out: true, p: bezier([ex, lb.bottom - r.top + 6], [ex, og.top - r.top - 6], false) });
        }
        draw(performance.now());
        return;
      }
      for (const n of [...SOURCES, ...OUTPUTS]) {
        const el = nodes.current.get(n.id);
        if (!el) continue;
        const b = el.getBoundingClientRect();
        const out = !SOURCES.includes(n);
        const nx = b.left - r.left + (out ? 0 : b.width);
        const ny = b.top - r.top + b.height / 2;
        // Meet the engine at its rim, so lines never cross the mark.
        const ang = Math.atan2(ny - ey, nx - ex);
        const tx = ex + rad * Math.cos(ang);
        const ty = ey + rad * Math.sin(ang);
        const [a, b2] = out ? [[tx, ty], [nx, ny]] : [[nx, ny], [tx, ty]];
        paths.push({ id: n.id, business: !!n.business, out, p: bezier(a, b2, true) });
      }
      draw(performance.now());
    }

    function draw(now: number) {
      if (!root || !ctx) return;
      const r = root.getBoundingClientRect();
      ctx.clearRect(0, 0, r.width, r.height);
      const act = activeRef.current;
      for (const path of paths) {
        const trunk = path.id.startsWith("trunk");
        const on =
          trunk ||
          (act ? act === path.id || act === "engine" : !path.out || lit.current.includes(path.id));
        const e = ease(emph, path.id, on ? 1 : 0);
        const sl = ease(sel, path.id, act === path.id ? 1 : 0);
        const col = path.business ? COLORS.business : path.out ? COLORS.output : COLORS.source;
        ctx.beginPath();
        path.p.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
        ctx.setLineDash(path.business ? [6, 6] : []);
        ctx.lineWidth = 1.5 + sl;
        ctx.strokeStyle = `rgba(${col},${0.12 + 0.48 * e})`;
        ctx.stroke();
        if (reduced) continue;
        // Data packets: small squares travelling into the engine and out to the capabilities.
        ctx.setLineDash([]);
        const count = trunk ? 6 : path.business ? 2 : 4;
        const speed = path.business ? 0.00012 : 0.0002;
        for (let k = 0; k < count; k++) {
          const s = ((now - t0) * speed + k / count + path.id.length * 0.07) % 1;
          const pt = path.p[Math.floor(s * (path.p.length - 1))];
          if (!pt) continue;
          const size = 3.5 + 1.5 * sl;
          ctx.fillStyle = `rgba(${col},${0.2 + 0.75 * e})`;
          ctx.fillRect(pt[0] - size / 2, pt[1] - size / 2, size, size);
        }
      }
    }

    const loop = (now: number) => {
      draw(now);
      if (visible && !reduced) raf = requestAnimationFrame(loop);
    };
    redraw.current = () => draw(performance.now());
    const io = new IntersectionObserver(([entry]) => {
      visible = !!entry?.isIntersecting;
      cancelAnimationFrame(raf);
      if (visible) raf = requestAnimationFrame(loop);
    });
    io.observe(root);
    const ro = new ResizeObserver(layout);
    ro.observe(root);
    layout();
    return () => {
      io.disconnect();
      ro.disconnect();
      cancelAnimationFrame(raf);
    };
    // Labels are translated; relayout when the language (and so label length) changes.
  }, [t]); // eslint-disable-line react-hooks/exhaustive-deps

  // Without the animation loop (reduced motion), redraw when the selection or phase changes.
  useEffect(() => {
    redraw.current();
  }, [active, phase]);
  useEffect(() => () => window.clearTimeout(clearTimer.current), []);

  const selected =
    active === "engine"
      ? { label: t("flow.engineLabel"), detail: t("flow.engineDetail"), business: false }
      : (() => {
          const n = [...SOURCES, ...OUTPUTS].find((x) => x.id === active);
          return n ? { label: n.label, detail: t(`flow.node.${n.id}`), business: !!n.business } : null;
        })();

  const nodeButton = (n: FlowNode, side: "in" | "out") => {
    const on =
      active === n.id || (!active && side === "out" && (current.outputs as readonly string[]).includes(n.id));
    return (
      <button
        key={n.id}
        type="button"
        ref={(el) => {
          if (el) nodes.current.set(n.id, el);
        }}
        onMouseEnter={() => enter(n.id)}
        onMouseLeave={leave}
        onFocus={() => enter(n.id)}
        onBlur={leave}
        onClick={() => enter(n.id)}
        aria-describedby="flow-detail"
        className={cx(
          "flex items-center gap-2.5 rounded-xl border bg-[#0b0b0f]/55 p-1 text-left backdrop-blur-md transition-all duration-500 lg:w-full lg:px-2.5 lg:py-2",
          n.business ? "border-dashed border-sky-300/45" : "border-white/15",
          on
            ? "border-orange-300 bg-[#0b0b0f]/80 shadow-[0_0_24px_rgb(251_146_60/0.25)]"
            : "hover:bg-[#0b0b0f]/70",
          side === "out" && !on && !active && "opacity-60",
          side === "in" && "w-full justify-center lg:justify-start",
          side === "out" && "pr-3 lg:flex-row-reverse lg:pr-2.5 lg:text-right",
        )}
      >
        <span
          className={cx(
            "grid size-7 shrink-0 place-items-center rounded-lg lg:size-8",
            n.business
              ? "bg-sky-300/15 text-sky-200"
              : side === "out"
                ? "bg-teal-400/20 text-teal-100"
                : "bg-orange-400/15 text-orange-300",
          )}
        >
          <n.icon className="size-4" aria-hidden />
        </span>
        <span className={cx("min-w-0 flex-1", side === "in" && "sr-only lg:not-sr-only lg:block")}>
          <span className="block text-[12.5px] leading-tight font-semibold text-white lg:text-[13px]">
            {n.label}
          </span>
          {n.business && (
            <span className="mt-0.5 inline-block rounded-full border border-sky-300/40 px-1.5 text-[9.5px] font-semibold tracking-wide text-sky-200 uppercase">
              {t("flow.businessPill")}
            </span>
          )}
        </span>
      </button>
    );
  };

  return (
    <section
      ref={section}
      id="flow"
      className="story-pin relative h-[340svh] bg-[#0b0b0f] text-white"
      aria-labelledby="flow-title"
    >
      <div className="sticky top-0 h-svh overflow-hidden">
        {PHASES.map((ph, i) => (
          <img
            key={ph.key}
            src={ph.image}
            alt={t(`flow.${ph.key}Alt`)}
            aria-hidden={i !== phase}
            className={cx(
              "story-zoom absolute inset-0 size-full object-cover transition-opacity duration-[1200ms]",
              i === phase ? "opacity-100" : "opacity-0",
            )}
            loading="lazy"
            decoding="async"
          />
        ))}
        {/* Darkened toward the middle and the text, so the flow reads as light rising from the site. */}
        <div
          className="absolute inset-0 bg-[radial-gradient(ellipse_at_55%_60%,rgb(11_11_15/0.55),rgb(11_11_15/0.85)_75%),linear-gradient(to_bottom,rgb(11_11_15/0.75),transparent_35%)]"
          aria-hidden
        />
        <div className={cx(wrapCls, "relative grid h-full grid-rows-[auto_1fr_auto] gap-3 pt-[9svh] pb-[4svh] sm:gap-4 lg:gap-6")}>
          <div className="grid max-w-3xl justify-items-start gap-2.5">
            <span className="lp-eyebrow !text-orange-300">{t("flow.eyebrow")}</span>
            <h2 id="flow-title" className="sr-only">
              {t("flow.srTitle")}
            </h2>
            <div
              className="relative h-[1em] w-full text-[48px] leading-none font-semibold tracking-[-0.045em] sm:text-[72px] lg:text-[88px]"
              aria-hidden
            >
              {PHASES.map((ph, i) => (
                <span key={ph.key} className="story-beat absolute inset-0" data-active={i === phase}>
                  {t(`flow.${ph.key}Name`)}
                </span>
              ))}
            </div>
            <div className="relative min-h-[3.4rem] w-full sm:min-h-[3rem]">
              {PHASES.map((ph, i) => (
                <p
                  key={ph.key}
                  className="story-beat absolute inset-0 max-w-2xl text-[14px] leading-snug text-white/80 sm:text-[16px]"
                  data-active={i === phase}
                  aria-hidden={i !== phase}
                >
                  {t(`flow.${ph.key}Line`)}
                </p>
              ))}
            </div>
            <div className="flex items-center gap-3" aria-hidden>
              {PHASES.map((ph, i) => (
                <span
                  key={ph.key}
                  className={cx(
                    "flex items-center gap-2 text-[11px] font-semibold tracking-[0.14em] uppercase transition-colors duration-500",
                    i === phase ? "text-white" : "text-white/40",
                  )}
                >
                  <span
                    className={cx(
                      "h-0.5 rounded-full transition-all duration-500",
                      i === phase ? "w-8 bg-orange-300" : "w-4 bg-white/30",
                    )}
                  />
                  {t(`flow.${ph.key}Name`)}
                </span>
              ))}
            </div>
          </div>

          <div ref={wrap} className="relative min-h-0">
            <canvas ref={canvas} className="pointer-events-none absolute inset-0" aria-hidden />
            <div className="relative grid h-full content-between justify-items-start gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,0.8fr)_minmax(0,1fr)] lg:content-center lg:items-center lg:gap-14">
              <div
                ref={srcGroup}
                className="grid w-full grid-cols-8 gap-1 lg:grid-cols-1 lg:gap-1.5"
                role="group"
                aria-label={t("flow.sourcesGroup")}
              >
                {SOURCES.map((n) => nodeButton(n, "in"))}
              </div>
              <div className="grid justify-items-center justify-self-center">
                <div
                  ref={engine}
                  tabIndex={0}
                  role="button"
                  aria-describedby="flow-detail"
                  aria-label={t("flow.engineLabel")}
                  onMouseEnter={() => enter("engine")}
                  onMouseLeave={leave}
                  onFocus={() => enter("engine")}
                  onBlur={leave}
                  className="relative grid size-[76px] place-items-center rounded-full border border-orange-300/30 bg-[radial-gradient(circle,rgb(251_146_60/0.32),rgb(11_11_15/0.6)_70%)] outline-none backdrop-blur-sm focus-visible:ring-2 focus-visible:ring-orange-300 sm:size-[120px] lg:size-[190px]"
                >
                  <span className="absolute inset-[-18px] rounded-full border border-white/10 lg:inset-[-26px]" aria-hidden />
                  <span className="absolute inset-[-36px] hidden rounded-full border border-white/5 lg:block" aria-hidden />
                  <ShieldCheck
                    className="size-10 text-orange-200 drop-shadow-[0_0_30px_rgb(251_146_60/0.7)] motion-safe:animate-[pulse_4s_ease-in-out_infinite] sm:size-14 lg:size-20"
                    strokeWidth={1.4}
                    aria-hidden
                  />
                </div>
                <div ref={engineLabel} className="mt-2 grid justify-items-center gap-1.5 lg:mt-8">
                  <p className="text-center text-[12px] font-semibold text-white lg:text-sm">{t("flow.engineLabel")}</p>
                  <p className="hidden max-w-[16rem] text-center text-[11px] leading-snug text-white/60 lg:block">
                    {AI_HOSTS.join(" · ")}
                  </p>
                </div>
              </div>
              <div
                ref={outGroup}
                className="flex flex-wrap gap-1.5 lg:grid lg:gap-2"
                role="group"
                aria-label={t("flow.outputsGroup")}
              >
                {OUTPUTS.map((n) => nodeButton(n, "out"))}
              </div>
            </div>
          </div>

          {/* Fixed height and a cross-fade, so changing the selection never shifts the scene. */}
          <div
            id="flow-detail"
            aria-live="polite"
            className="hidden min-h-[68px] max-w-3xl content-start sm:grid rounded-2xl border border-white/12 bg-[#0b0b0f]/65 px-4 py-3 backdrop-blur-md"
          >
            {selected ? (
              <div key={active} className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <p className="text-[14px] font-semibold text-white">{selected.label}</p>
                  <p className="mt-0.5 text-[13px] leading-snug text-white/75">{selected.detail}</p>
                </div>
                {selected.business && (
                  <span className="grid justify-items-end gap-1 text-right">
                    <span className="rounded-full border border-sky-300/40 px-2 py-0.5 text-[10px] font-semibold tracking-wide text-sky-200 uppercase">
                      {t("flow.businessPill")}
                    </span>
                    <span className="text-[11px] text-white/60">{t("flow.businessNote")}</span>
                  </span>
                )}
              </div>
            ) : (
              <p className="flex items-center gap-2 text-[13px] leading-snug text-white/70">
                <Network className="size-4 shrink-0 text-orange-300" aria-hidden />
                {t("flow.hint")}
              </p>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
