import type { CanvasRenderingTarget2D } from 'fancy-canvas'
import type { IPrimitivePaneRenderer, IPrimitivePaneView, ISeriesPrimitive, Logical, PrimitiveHoveredItem, SeriesAttachedParameter, Time } from 'lightweight-charts'
import { formatPrice } from '@/i18n/format'
import { distance, extension, retracement, toLogical, type Drawing } from './geometry'

export interface Profile { low: number; high: number; volumes: number[]; point_of_control: number; value_low: number; value_high: number }
export interface Cloud { ts: number[]; a: (number | null)[]; b: (number | null)[] }
export interface LayerState { drawings: Drawing[]; selected: string | null; times: number[]; profile: Profile | null; cloud: Cloud | null; colors: Record<string, string> }
interface Shape { id: string; segments: [number, number, number, number][]; handles: [number, number][] }

/** Draws what the library has no series for: the user's drawings, volume by price and the Ichimoku cloud. */
export class Layer implements ISeriesPrimitive<Time> {
  private host: SeriesAttachedParameter<Time> | null = null
  private shapes: Shape[] = []
  private readonly behind: IPrimitivePaneView
  private readonly front: IPrimitivePaneView
  constructor(private state: LayerState) {
    const view = (draw: (ctx: CanvasRenderingContext2D, width: number, height: number) => void): IPrimitivePaneRenderer => ({
      draw: (target: CanvasRenderingTarget2D) => target.useMediaCoordinateSpace(({ context, mediaSize }) => draw(context, mediaSize.width, mediaSize.height)),
    })
    const back = view((ctx, w) => this.background(ctx, w))
    const top = view((ctx, w) => this.foreground(ctx, w))
    this.behind = { zOrder: () => 'bottom', renderer: () => back }
    this.front = { zOrder: () => 'top', renderer: () => top }
  }
  attached(p: SeriesAttachedParameter<Time>) { this.host = p }
  detached() { this.host = null }
  paneViews() { return [this.behind, this.front] }
  update(patch: Partial<LayerState>) {
    this.state = { ...this.state, ...patch }
    this.host?.requestUpdate()
  }
  /** Which drawing is under the pointer, and which of its points when it is close to one. */
  pick(x: number, y: number): { id: string; handle: number | null } | null {
    for (const s of [...this.shapes].reverse()) {
      const handle = s.handles.findIndex(([hx, hy]) => Math.hypot(hx - x, hy - y) < 10)
      if (handle >= 0) return { id: s.id, handle }
      if (s.segments.some((l) => distance(x, y, ...l) < 6)) return { id: s.id, handle: null }
    }
    return null
  }
  hitTest(x: number, y: number): PrimitiveHoveredItem | null {
    const hit = this.pick(x, y)
    return hit && { externalId: hit.id, zOrder: 'top', cursorStyle: hit.handle === null ? 'pointer' : 'grab' }
  }
  private x(seconds: number): number | null {
    const at = toLogical(this.state.times, seconds)
    return at === null || !this.host ? null : this.host.chart.timeScale().logicalToCoordinate(at as Logical)
  }
  private y(price: number): number | null {
    return this.host?.series.priceToCoordinate(price) ?? null
  }

  private background(ctx: CanvasRenderingContext2D, width: number) {
    const { profile, cloud, colors } = this.state
    if (cloud) {
      ctx.globalAlpha = 0.14
      for (let i = 1; i < cloud.ts.length; i++) {
        const [a0, b0, a1, b1] = [cloud.a[i - 1], cloud.b[i - 1], cloud.a[i], cloud.b[i]]
        if (a0 == null || b0 == null || a1 == null || b1 == null) continue
        const [x0, x1] = [this.x(cloud.ts[i - 1]!), this.x(cloud.ts[i]!)]
        const ys = [a0, a1, b1, b0].map((v) => this.y(v))
        if (x0 === null || x1 === null || ys.includes(null)) continue
        ctx.fillStyle = (a1 >= b1 ? colors.up : colors.down)!
        ctx.beginPath()
        ctx.moveTo(x0, ys[0]!); ctx.lineTo(x1, ys[1]!); ctx.lineTo(x1, ys[2]!); ctx.lineTo(x0, ys[3]!)
        ctx.fill()
      }
      ctx.globalAlpha = 1
    }
    if (profile) {
      const size = (profile.high - profile.low) / profile.volumes.length
      const most = Math.max(...profile.volumes)
      profile.volumes.forEach((v, i) => {
        const [top, bottom] = [this.y(profile.low + size * (i + 1)), this.y(profile.low + size * i)]
        if (top === null || bottom === null) return
        const middle = profile.low + size * (i + 0.5)
        ctx.globalAlpha = middle >= profile.value_low && middle <= profile.value_high ? 0.42 : 0.2
        ctx.fillStyle = colors.muted!
        ctx.fillRect(0, top + 0.5, (v / most) * width * 0.24, Math.max(bottom - top - 1, 1))
      })
      ctx.globalAlpha = 1
      const poc = this.y(profile.point_of_control)
      if (poc !== null) {
        ctx.strokeStyle = colors.warn!
        ctx.lineWidth = 1.5
        ctx.beginPath(); ctx.moveTo(0, poc); ctx.lineTo(width * 0.24, poc); ctx.stroke()
      }
    }
  }

  private foreground(ctx: CanvasRenderingContext2D, width: number) {
    const { drawings, selected, colors } = this.state
    ctx.font = '11px "IBM Plex Mono", monospace'
    ctx.textBaseline = 'bottom'
    this.shapes = drawings.map((d) => {
      const points = d.points.map((p) => [this.x(Date.parse(p.ts) / 1000), this.y(Number(p.price))] as const)
      const shape: Shape = { id: d.id, segments: [], handles: [] }
      if (points.some(([x, y]) => x === null || y === null)) return shape
      const xy = points as unknown as [number, number][]
      const color = colors[d.color]!
      ctx.strokeStyle = ctx.fillStyle = color
      ctx.lineWidth = d.id === selected ? 2.5 : 1.5
      const line = (x1: number, y1: number, x2: number, y2: number) => {
        ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke()
        shape.segments.push([x1, y1, x2, y2])
      }
      const label = (text: string, x: number, y: number) => {
        const w = ctx.measureText(text).width
        const left = Math.min(Math.max(x, 2), width - w - 4)
        ctx.fillStyle = colors.surface!
        ctx.globalAlpha = 0.85
        ctx.fillRect(left - 2, y - 14, w + 4, 13)
        ctx.globalAlpha = 1
        ctx.fillStyle = colors.ink!
        ctx.fillText(text, left, y - 2)
        ctx.fillStyle = color
      }
      const [p, q, r] = xy
      const levels = (list: { ratio: number; price: number }[], from: number, to: number) => {
        for (const l of list) {
          const y = this.y(l.price)
          if (y === null) continue
          line(from, y, to, y)
          label(`${l.ratio} · ${formatPrice(l.price)}`, from + 4, y)
        }
      }
      if (d.kind === 'horizontal') {
        line(0, p![1], width, p![1])
        label(`${d.text ? `${d.text} · ` : ''}${formatPrice(d.points[0]!.price)}`, 4, p![1])
      } else if (d.kind === 'note') {
        ctx.beginPath(); ctx.arc(p![0], p![1], 4, 0, 7); ctx.fill()
        label(d.text, p![0] + 8, p![1] + 6)
        const w = ctx.measureText(d.text).width
        shape.segments.push([p![0], p![1], p![0] + 8 + w, p![1]])
      } else if (q) {
        if (d.kind === 'rectangle') {
          const [x, y, w, h] = [Math.min(p![0], q[0]), Math.min(p![1], q[1]), Math.abs(q[0] - p![0]), Math.abs(q[1] - p![1])]
          ctx.globalAlpha = 0.12
          ctx.fillRect(x, y, w, h)
          ctx.globalAlpha = 1
          line(x, y, x + w, y); line(x + w, y, x + w, y + h); line(x + w, y + h, x, y + h); line(x, y + h, x, y)
        } else {
          if (d.kind !== 'trendline') ctx.setLineDash([4, 4])
          line(p![0], p![1], q[0], q[1])
          if (r) line(q[0], q[1], r[0], r[1])
          ctx.setLineDash([])
          const price = d.points.map((x) => Number(x.price))
          if (d.kind === 'fib_retracement') levels(retracement(price[0]!, price[1]!), Math.min(p![0], q[0]), Math.max(p![0], q[0], Math.min(p![0], q[0]) + 120))
          if (d.kind === 'fib_extension' && r) levels(extension(price[0]!, price[1]!, price[2]!), r[0], Math.max(r[0] + 160, width * 0.95))
        }
        if (d.text) label(d.text, q[0] + 4, q[1])
      }
      if (d.id === selected) {
        for (const [x, y] of xy) {
          shape.handles.push([x, y])
          ctx.fillStyle = colors.surface!
          ctx.strokeStyle = color
          ctx.lineWidth = 2
          ctx.beginPath(); ctx.arc(x, y, 5, 0, 7); ctx.fill(); ctx.stroke()
        }
      }
      return shape
    })
  }
}
