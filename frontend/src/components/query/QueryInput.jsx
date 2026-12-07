'use client';

import { useRef, useState } from 'react';
import { Play, X, Zap, Lock, BookOpen, Sparkles, Search } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

export default function QueryInput({
  value,
  onChange,
  onSubmit,
  isLoading,
  disabled = false,
  isHistoryView = false,
  error = null,
  tableSelector = null
}) {
  const inputRef = useRef(null);
  const [validationWarning, setValidationWarning] = useState(null);

  const validateAndSubmit = (raw) => {
    const trimmed = (raw || '').trim();
    if (trimmed.length < 2 || !/[a-zA-Z]{2,}/.test(trimmed)) {
      setValidationWarning('Please enter a clear question (at least 2 letters).');
      return;
    }
    setValidationWarning(null);
    onSubmit(trimmed);
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      if (!isLoading && !disabled && value.trim() && !isHistoryView) {
        validateAndSubmit(value);
      }
    }
  };

  const clearInput = () => {
    onChange('');
    inputRef.current?.focus();
  };

  const isBusy = isLoading;

  return (
    <div className="relative group w-full flex flex-col gap-2">
      {tableSelector && (
        <div className="flex-shrink-0 self-start z-20">
          {tableSelector}
        </div>
      )}
      
      <div className="relative w-full">
        {/* Glowing background effect */}
        <div className="absolute -inset-0.5 bg-gradient-to-r from-blue-500 to-purple-500 rounded-2xl opacity-20 group-focus-within:opacity-40 blur transition duration-500"></div>
        
        <div className={`relative bg-white dark:bg-slate-800 rounded-2xl shadow-lg shadow-slate-200/50 dark:shadow-slate-900/50 border ${
          error ? 'border-red-500/50' : isHistoryView ? 'border-blue-300 dark:border-blue-800/50 bg-blue-50/50 dark:bg-blue-950/40' : 'border-slate-200/50 dark:border-slate-700/50'
        }`}>
          <div className="flex items-center gap-2 p-1">
            {/* Search Icon */}
            <div className="pl-3 pr-1 text-slate-400 dark:text-slate-500 hidden sm:block">
              {isHistoryView ? <Lock size={18} className="text-blue-500" /> : <Search size={18} strokeWidth={2.5} className="text-blue-500/70" />}
            </div>
            
            {/* Input */}
            <input
              ref={inputRef}
              type="text"
              maxLength={1000}
              value={value}
              onChange={(e) => {
                if (validationWarning) setValidationWarning(null);
                onChange(e.target.value);
              }}
              onKeyDown={handleKeyDown}
              placeholder={isHistoryView ? "History view (read-only)" : "Ask anything about your data..."}
              className={`flex-1 min-w-0 py-3.5 bg-transparent text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none text-sm font-medium ${isHistoryView ? 'text-blue-900 dark:text-blue-400' : ''}`}
              disabled={isBusy || disabled || isHistoryView}
            />
            
            {/* Clear Button */}
            <AnimatePresence>
              {value && !isBusy && !isHistoryView && (
                <motion.button
                  initial={{ opacity: 0, scale: 0.8 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0, scale: 0.8 }}
                  onClick={clearInput}
                  className="p-1.5 flex-shrink-0 text-slate-400 hover:text-slate-600 dark:hover:text-slate-300 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors"
                  title="Clear input"
                >
                  <X size={18} />
                </motion.button>
              )}
            </AnimatePresence>
            
            {value.length > 800 && (
              <span className={`text-[11px] font-mono px-1.5 flex-shrink-0 ${value.length >= 980 ? 'text-red-500' : 'text-amber-500'}`}>
                {value.length}/1000
              </span>
            )}

            {/* Run Query Button */}
            <motion.button
              whileHover={(!value.trim() || isBusy || disabled || isHistoryView) ? {} : { scale: 1.02 }}
              whileTap={(!value.trim() || isBusy || disabled || isHistoryView) ? {} : { scale: 0.95 }}
              onClick={() => validateAndSubmit(value)}
              disabled={!value.trim() || isBusy || disabled || isHistoryView}
              className={`px-6 py-3 flex-shrink-0 rounded-xl font-semibold text-sm transition-all duration-200 flex items-center gap-2 min-w-[120px] justify-center ${
                !value.trim() || isBusy || disabled || isHistoryView
                  ? (isHistoryView ? 'bg-blue-100 dark:bg-blue-900/40 text-blue-500 dark:text-blue-400 cursor-not-allowed border border-blue-200 dark:border-blue-800' : 'bg-slate-100 dark:bg-slate-800/80 text-slate-400 cursor-not-allowed')
                  : 'bg-gradient-to-r from-blue-600 to-purple-600 hover:from-blue-700 hover:to-purple-700 text-white shadow-lg shadow-blue-500/25 hover:shadow-blue-500/40'
              }`}
            >
              {isBusy ? (
                <>
                  <div className="w-4 h-4 border-2 border-white/50 border-t-white rounded-full animate-spin"></div>
                  <span>Processing...</span>
                </>
              ) : isHistoryView ? (
                <>
                  <Lock size={16} />
                  <span>History</span>
                </>
              ) : (
                <>
                  <Sparkles size={16} strokeWidth={2.5} />
                  <span>Run Query</span>
                </>
              )}
            </motion.button>
          </div>
          
          {/* Footer Help Text */}
          <div className="flex items-center gap-4 px-4 pb-2.5 text-xs text-slate-400 dark:text-slate-500 flex-wrap">
            <span className="flex items-center gap-1.5">
              <Zap size={14} className="text-blue-500 fill-blue-500/20" /> Powered by AI
            </span>
            <span className="w-px h-3 bg-slate-300 dark:bg-slate-700"></span>
            <span className="flex items-center gap-1.5">
              <Lock size={14} className="text-slate-500" /> Private
            </span>
            <span className="w-px h-3 bg-slate-300 dark:bg-slate-700"></span>
            <span className="flex items-center gap-1.5">
              <BookOpen size={14} className="text-slate-500" /> Read-only mode
            </span>
          </div>
        </div>
      </div>

      {validationWarning && (
        <p className="text-xs text-amber-600 dark:text-amber-400 px-2">{validationWarning}</p>
      )}
    </div>
  );
}
