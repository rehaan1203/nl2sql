'use client';

import React from 'react';
import { 
  CheckCircle2, 
  Loader2, 
  Zap, 
  Search, 
  GitFork, 
  Filter, 
  ShieldCheck, 
  Cpu, 
  Database,
  Check
} from 'lucide-react';

const STAGE_CONFIG = {
  cache_check: {
    label: 'Stage 0: Semantic Vector Cache',
    icon: Zap,
    desc: 'Sub-5ms query deduplication lookup'
  },
  hyse_expand: {
    label: 'Stage 1: HySE Query Expansion',
    icon: Search,
    desc: 'Domain synonym expansion & hypothetical SQL skeleton'
  },
  schema_retrieve: {
    label: 'Stage 2: Hybrid Schema Retrieval',
    icon: Database,
    desc: 'Reciprocal Rank Fusion over BM25 + dense vectors'
  },
  join_resolve: {
    label: 'Stage 3: SchemaGraph DAG Join Discovery',
    icon: GitFork,
    desc: 'Multi-hop foreign key traversal & junction resolution'
  },
  context_compress: {
    label: 'Stage 4: Contextual Schema Compression',
    icon: Filter,
    desc: 'Column pruning & distinct sample value injection'
  },
  crag_evaluate: {
    label: 'Stage 5: Corrective RAG Confidence',
    icon: ShieldCheck,
    desc: 'Confidence scoring & sufficiency evaluation'
  },
  sql_generate: {
    label: 'Stage 6: Multi-Model Generation',
    icon: Cpu,
    desc: 'Sub-second SQL synthesis via Groq / Mistral'
  },
  critic_validate: {
    label: 'Two-Tier SQL Critic & Self-Healing',
    icon: ShieldCheck,
    desc: 'AST safety verification & DB EXPLAIN dry-run'
  },
  execution_complete: {
    label: 'Database Execution & Insights',
    icon: CheckCircle2,
    desc: 'Running verified SQL & generating business summary'
  }
};

const STAGE_ORDER = [
  'cache_check',
  'hyse_expand',
  'schema_retrieve',
  'join_resolve',
  'context_compress',
  'crag_evaluate',
  'sql_generate',
  'critic_validate',
  'execution_complete'
];

export default function NeuralLoader({ milestones = [], activeStep = null, totalElapsedMs = 0 }) {
  const milestoneMap = React.useMemo(() => {
    const map = {};
    milestones.forEach((m) => {
      map[m.step] = m;
    });
    return map;
  }, [milestones]);

  const activeIndex = STAGE_ORDER.indexOf(activeStep);

  return (
    <div className="w-full max-w-2xl mx-auto my-6 p-6 rounded-2xl bg-slate-900/90 border border-slate-800 shadow-2xl backdrop-blur-xl text-slate-100 transition-all">
      {/* Header with live orbital pulse and timer */}
      <div className="flex items-center justify-between pb-4 border-b border-slate-800/80 mb-5">
        <div className="flex items-center gap-3">
          <div className="relative flex items-center justify-center w-8 h-8 rounded-full bg-blue-500/20 text-blue-400">
            <span className="absolute inset-0 rounded-full animate-ping bg-blue-500/20" />
            <Loader2 className="w-4 h-4 animate-spin text-blue-400" />
          </div>
          <div>
            <h3 className="font-semibold text-sm tracking-wide text-slate-100 flex items-center gap-2">
              Neural CRAG Knowledge Pipeline
              <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-medium bg-blue-500/10 text-blue-400 border border-blue-500/20">
                ACTIVE
              </span>
            </h3>
            <p className="text-xs text-slate-400">6-Stage Corrective RAG + Multi-Model LLM Engine</p>
          </div>
        </div>

        {totalElapsedMs > 0 && (
          <div className="text-right">
            <span className="font-mono text-xs text-slate-400">Total: </span>
            <span className="font-mono text-xs font-bold text-emerald-400">{totalElapsedMs}ms</span>
          </div>
        )}
      </div>

      {/* Granular Milestones Timeline */}
      <div className="space-y-3">
        {STAGE_ORDER.map((stepKey, idx) => {
          const config = STAGE_CONFIG[stepKey];
          const record = milestoneMap[stepKey];
          const Icon = config.icon;
          const isDone = Boolean(record && record.status === 'completed');
          const isHit = Boolean(record && record.status === 'hit');
          const isActive = activeStep === stepKey || (!isDone && activeIndex === idx);
          const isPending = !isDone && !isHit && !isActive;

          // Compute contextual badge pills
          let pill = null;
          if (isHit) {
            pill = `CACHE HIT (${Math.round((record.similarity || 1) * 100)}%)`;
          } else if (isDone && record.elapsed_ms !== undefined) {
            pill = `${record.elapsed_ms}ms`;
          } else if (record?.confidence !== undefined) {
            pill = `Score: ${Math.round(record.confidence * 100)}%`;
          }

          return (
            <div
              key={stepKey}
              className={`flex items-center justify-between p-2.5 rounded-xl transition-all duration-300 ${
                isActive
                  ? 'bg-blue-950/40 border border-blue-500/30 shadow-sm shadow-blue-500/10'
                  : isDone || isHit
                  ? 'bg-slate-800/40 border border-slate-800/60'
                  : 'opacity-40 border border-transparent'
              }`}
            >
              <div className="flex items-center gap-3 min-w-0">
                {/* State indicator icon */}
                <div
                  className={`w-7 h-7 rounded-lg flex items-center justify-center shrink-0 transition-colors ${
                    isDone || isHit
                      ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                      : isActive
                      ? 'bg-blue-500/20 text-blue-400 border border-blue-500/40'
                      : 'bg-slate-800 text-slate-500'
                  }`}
                >
                  {isDone || isHit ? (
                    <Check className="w-3.5 h-3.5" />
                  ) : isActive ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Icon className="w-3.5 h-3.5" />
                  )}
                </div>

                {/* Stage info */}
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span
                      className={`text-xs font-medium truncate ${
                        isDone || isHit
                          ? 'text-slate-200'
                          : isActive
                          ? 'text-blue-300 font-semibold'
                          : 'text-slate-400'
                      }`}
                    >
                      {config.label}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-400 truncate">{config.desc}</p>
                </div>
              </div>

              {/* Status Pill Badge */}
              <div className="shrink-0 ml-3">
                {pill && (
                  <span
                    className={`font-mono text-[10px] font-semibold px-2 py-0.5 rounded-full border ${
                      isHit
                        ? 'bg-amber-500/10 text-amber-400 border-amber-500/20'
                        : isDone
                        ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                        : 'bg-slate-800 text-slate-400 border-slate-700'
                    }`}
                  >
                    {pill}
                  </span>
                )}
                {isActive && !pill && (
                  <span className="font-mono text-[10px] text-blue-400 animate-pulse">Running...</span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
