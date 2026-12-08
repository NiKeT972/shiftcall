import { useMemo } from 'react'
import { Background, Handle, MarkerType, Position, ReactFlow } from '@xyflow/react'
import { CheckCircle2, Circle, Clock, Loader2 } from 'lucide-react'

// Fixed layout for the run graph (the topology itself comes from LangGraph via /api/graph).
const POS = {
  __start__: [0, 95], roster: [90, 70], call: [330, 70], gather: [570, 70],
  retry: [570, 210], escalate: [810, 70], notify: [1050, 70], __end__: [1290, 95],
}

const AGENT_COLOR = { roster: 'var(--chart-branch)', calling: 'var(--chart-reason)', escalation: 'var(--chart-trend)' }
const EDGE_COLOR = { active: '#a93714', idle: '#d7beb2' }

function StepNode({ data }) {
  const st = data.state?.status
  const Icon = st === 'done' ? CheckCircle2 : st === 'running' ? Loader2 : st === 'waiting' ? Clock : Circle
  const ring = st === 'running' ? 'ring-2 ring-sky-400' : st === 'waiting' ? 'ring-2 ring-amber-300' : st === 'done' ? 'ring-1 ring-emerald-300' : ''
  const total = data.state?.total
  return (
    <div className={`w-52 rounded-lg border border-slate-200 bg-white shadow-sm ${ring}`}>
      <Handle type="target" position={Position.Left} className="!bg-slate-400" />
      <Handle type="target" id="top" position={Position.Top} className="!bg-slate-400" />
      <div className="h-1 rounded-t-lg" style={{ background: AGENT_COLOR[data.agent] || '#94a3b8' }} />
      <div className="px-3 py-2">
        <div className="flex items-center gap-1.5 text-sm font-semibold text-brand-900">
          <Icon size={14} className={st === 'running' ? 'animate-spin text-sky-600' : st === 'done' ? 'text-emerald-600' : st === 'waiting' ? 'text-amber-600' : 'text-slate-300'} />
          {data.title}
        </div>
        <div className="text-[11px] text-slate-500">{data.subtitle}</div>
        {data.state?.detail && <div className="mt-1 text-[11px] text-brand-800">{data.state.detail}</div>}
        {total ? (
          <div className="mt-1.5 h-1.5 rounded bg-slate-100">
            <div className="h-1.5 rounded bg-brand-600 transition-all" style={{ width: `${Math.min(100, (100 * (data.state.done || 0)) / total)}%` }} />
          </div>
        ) : null}
      </div>
      <Handle type="source" position={Position.Right} className="!bg-slate-400" />
      <Handle type="source" id="bottom" position={Position.Bottom} className="!bg-slate-400" />
    </div>
  )
}

function Terminal({ data }) {
  return (
    <div className="rounded-full bg-brand-900 px-3 py-1 text-xs font-medium text-white">
      <Handle type="target" position={Position.Left} className="!bg-slate-400" />
      {data.title}
      <Handle type="source" position={Position.Right} className="!bg-slate-400" />
    </div>
  )
}

const nodeTypes = { step: StepNode, terminal: Terminal }

export default function RunGraph({ topology, states }) {
  const { nodes, edges } = useMemo(() => {
    if (!topology) return { nodes: [], edges: [] }
    const nodes = topology.nodes.map((n) => {
      const [x, y] = POS[n.id] || [0, 0]
      const terminal = n.id.startsWith('__')
      return { id: n.id, type: terminal ? 'terminal' : 'step', position: { x, y }, draggable: false,
               data: { ...n, state: states[n.id] } }
    })
    const edges = topology.edges.map((e) => {
      const toRetry = e.target === 'retry'
      const fromRetry = e.source === 'retry'
      const active = states[e.source]?.status === 'done' && states[e.target]?.status
      const color = active ? EDGE_COLOR.active : EDGE_COLOR.idle
      return {
        id: `${e.source}-${e.target}`, source: e.source, target: e.target,
        sourceHandle: toRetry ? 'bottom' : undefined, targetHandle: undefined,
        animated: states[e.target]?.status === 'running', type: 'smoothstep',
        style: { stroke: color, strokeDasharray: e.conditional ? '5 4' : undefined, strokeWidth: 1.5 },
        markerEnd: { type: MarkerType.ArrowClosed, color },
        label: toRetry ? 'unanswered' : fromRetry ? 'after retry' : undefined,
        labelStyle: { fontSize: 10, fill: '#64748b' },
      }
    })
    return { nodes, edges }
  }, [topology, states])

  return (
    <div className="h-[330px]">
      <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.12 }}
        nodesDraggable={false} nodesConnectable={false} elementsSelectable={false} panOnDrag zoomOnScroll={false}
        proOptions={{ hideAttribution: true }}>
        <Background color="var(--color-divider)" gap={18} />
      </ReactFlow>
    </div>
  )
}
