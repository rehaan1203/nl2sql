'use client';

import React, { useState } from 'react';
import { Database, GitFork, Key, ArrowRight, Layers, Table } from 'lucide-react';

export default function SchemaGraphViewer({ schema = null, activeJoinPaths = [], activeTables = [] }) {
  const [selectedTable, setSelectedTable] = useState(null);

  const tables = schema?.tables || [];
  const relationships = schema?.relationships || {};

  const highlightedTables = new Set(activeTables);

  return (
    <div className="w-full rounded-2xl bg-slate-900/80 border border-slate-800 p-6 backdrop-blur-xl shadow-xl text-slate-100">
      {/* Header */}
      <div className="flex items-center justify-between pb-4 border-b border-slate-800 mb-6">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-xl bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
            <GitFork className="w-5 h-5" />
          </div>
          <div>
            <h3 className="font-semibold text-sm tracking-wide text-slate-100 flex items-center gap-2">
              SchemaGraph DAG & Relationships
              <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 border border-slate-700">
                {tables.length} Tables
              </span>
            </h3>
            <p className="text-xs text-slate-400">Foreign-key dependency graph resolved in 0ms</p>
          </div>
        </div>

        {activeJoinPaths.length > 0 && (
          <div className="flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 text-xs font-mono">
            <span>{activeJoinPaths.length} Active Joins Discovered</span>
          </div>
        )}
      </div>

      {/* Grid of Tables */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 mb-6">
        {tables.map((table) => {
          const isHighlighted = highlightedTables.has(table.name);
          const isSelected = selectedTable?.name === table.name;
          const related = relationships[table.name] || [];

          return (
            <div
              key={table.name}
              onClick={() => setSelectedTable(isSelected ? null : table)}
              className={`p-4 rounded-xl cursor-pointer transition-all duration-200 border ${
                isHighlighted
                  ? 'bg-blue-950/40 border-blue-500/50 shadow-md shadow-blue-500/10'
                  : isSelected
                  ? 'bg-slate-800/80 border-indigo-500/50'
                  : 'bg-slate-800/40 border-slate-700/60 hover:bg-slate-800/60'
              }`}
            >
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <Table className={`w-4 h-4 ${isHighlighted ? 'text-blue-400' : 'text-slate-400'}`} />
                  <span className="font-mono text-xs font-semibold text-slate-200">{table.name}</span>
                </div>
                <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-700/50 text-slate-400">
                  {table.row_count ?? 0} rows
                </span>
              </div>

              {/* Columns summary preview */}
              <div className="space-y-1 mb-3">
                {(table.columns || []).slice(0, 4).map((col) => (
                  <div key={col.name} className="flex items-center justify-between text-[11px] text-slate-400">
                    <span className="flex items-center gap-1 font-mono">
                      {col.primary_key && <Key className="w-2.5 h-2.5 text-amber-400" />}
                      {col.name}
                    </span>
                    <span className="text-[10px] text-slate-400">{col.type}</span>
                  </div>
                ))}
                {(table.columns || []).length > 4 && (
                  <div className="text-[10px] text-slate-400 font-mono">
                    + {(table.columns || []).length - 4} more columns
                  </div>
                )}
              </div>

              {/* Related Tables Pills */}
              {related.length > 0 && (
                <div className="pt-2 border-t border-slate-700/50 flex flex-wrap gap-1">
                  {related.map((rel) => (
                    <span
                      key={rel}
                      className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-indigo-500/10 text-indigo-300 border border-indigo-500/20 flex items-center gap-1"
                    >
                      <ArrowRight className="w-2.5 h-2.5" />
                      {rel}
                    </span>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Selected Table Detail Drawer */}
      {selectedTable && (
        <div className="p-4 rounded-xl bg-slate-800/60 border border-slate-700 mt-4">
          <div className="flex items-center justify-between mb-3">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Table Schema Detail: {selectedTable.name}
            </h4>
            <span className="text-xs font-mono text-slate-400">
              {selectedTable.columns?.length || 0} Total Columns
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-700 text-slate-400 uppercase tracking-wider text-[10px]">
                  <th className="py-2 px-3">Column</th>
                  <th className="py-2 px-3">Type</th>
                  <th className="py-2 px-3">Constraint</th>
                  <th className="py-2 px-3">Foreign Key Reference</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800 font-mono">
                {(selectedTable.columns || []).map((col) => (
                  <tr key={col.name} className="hover:bg-slate-700/30">
                    <td className="py-2 px-3 text-slate-200 flex items-center gap-1">
                      {col.primary_key && <Key className="w-3 h-3 text-amber-400" />}
                      {col.name}
                    </td>
                    <td className="py-2 px-3 text-slate-400">{col.type}</td>
                    <td className="py-2 px-3">
                      {col.primary_key ? (
                        <span className="px-1.5 py-0.5 rounded bg-amber-500/10 text-amber-400 text-[10px]">
                          PRIMARY KEY
                        </span>
                      ) : !col.nullable ? (
                        <span className="px-1.5 py-0.5 rounded bg-slate-700 text-slate-300 text-[10px]">
                          NOT NULL
                        </span>
                      ) : (
                        <span className="text-slate-400 text-[10px]">NULLABLE</span>
                      )}
                    </td>
                    <td className="py-2 px-3 text-indigo-400">
                      {col.foreign_key || '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
