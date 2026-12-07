'use client';

import React, { createContext, useContext, useState, useEffect, useCallback, useRef } from 'react';
import { 
  executeSql as executeSqlAPI, 
  fetchHistory as fetchHistoryAPI, 
  clearHistoryAPI,
  streamQuery
} from '@/lib/api-client';
import { useDatabase } from './DatabaseContext';

const QueryContext = createContext(null);

export function QueryProvider({ children }) {
  const { activeTable, fetchSchema } = useDatabase();

  const [queryInput, setQueryInput] = useState('');
  const [isExecuting, setIsExecuting] = useState(false);
  const [isStreaming, setIsStreaming] = useState(false);
  const [milestones, setMilestones] = useState([]);
  const [activeStep, setActiveStep] = useState(null);
  const [totalElapsedMs, setTotalElapsedMs] = useState(0);
  const [currentResult, setCurrentResult] = useState(null);
  const [history, setHistory] = useState([]);
  const [chatMessages, setChatMessages] = useState([]);
  const [activeTab, setActiveTab] = useState('data');
  const [queryError, setQueryError] = useState(null);
  const [lastTokenUsage, setLastTokenUsage] = useState(null);

  const activeTableRef = useRef(activeTable);
  useEffect(() => {
    activeTableRef.current = activeTable;
  }, [activeTable]);

  const loadHistory = useCallback(async () => {
    try {
      const data = await fetchHistoryAPI(30);
      if (Array.isArray(data)) {
        setHistory(data);
      }
    } catch (err) {
      console.warn('Failed to load history:', err);
    }
  }, []);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const submitQuery = useCallback(async (nlPrompt, autoSwitch = true) => {
    const promptToRun = nlPrompt || queryInput;
    if (!promptToRun || !promptToRun.trim()) return;

    setIsStreaming(true);
    setIsExecuting(true);
    setQueryError(null);
    setMilestones([]);
    setActiveStep(null);
    setTotalElapsedMs(0);

    // Append user message to chat container
    const userMsg = {
      id: `msg-${Date.now()}`,
      role: 'user',
      content: promptToRun,
      timestamp: new Date().toISOString()
    };
    setChatMessages((prev) => [...prev, userMsg]);

    try {
      await streamQuery({
        naturalLanguage: promptToRun,
        currentTable: activeTableRef.current,
        autoSwitch,
        onMilestone: (step, status, data) => {
          setActiveStep(step);
          setMilestones((prev) => {
            const next = prev.filter((m) => m.step !== step);
            next.push({ step, status, ...data });
            return next;
          });
          if (data && data.elapsed_ms) {
            setTotalElapsedMs((prev) => prev + data.elapsed_ms);
          }
        },
        onComplete: (result) => {
          setCurrentResult(result);
          setIsStreaming(false);
          setIsExecuting(false);
          if (result?.token_usage) {
            setLastTokenUsage(result.token_usage);
          }

          // Append assistant response to chat
          const assistantMsg = {
            id: `msg-${Date.now() + 1}`,
            role: 'assistant',
            content: result.explanation || result.message || 'Query executed successfully.',
            sql: result.sql,
            data: result.data,
            columns: result.columns,
            success: result.success !== false,
            timestamp: new Date().toISOString()
          };
          setChatMessages((prev) => [...prev, assistantMsg]);

          // Refresh history and schema if mutating
          loadHistory();
          if (['INSERT', 'UPDATE', 'DELETE', 'CREATE', 'ALTER', 'DROP'].includes(result.operation_type)) {
            fetchSchema();
          }
        },
        onError: (err) => {
          console.error('Stream query error:', err);
          setQueryError(err.message || 'Query execution failed');
          setIsStreaming(false);
          setIsExecuting(false);

          const errorMsg = {
            id: `msg-${Date.now() + 1}`,
            role: 'assistant',
            content: err.message || 'Query execution failed',
            isError: true,
            timestamp: new Date().toISOString()
          };
          setChatMessages((prev) => [...prev, errorMsg]);
        }
      });
    } catch (err) {
      setQueryError(err.message || 'Stream initialization failed');
      setIsStreaming(false);
      setIsExecuting(false);
    }
  }, [queryInput, loadHistory, fetchSchema]);

  const executeManualSql = useCallback(async (sqlToRun) => {
    setIsExecuting(true);
    setQueryError(null);
    try {
      const res = await executeSqlAPI(sqlToRun);
      if (res && res.success) {
        setCurrentResult(res);
        loadHistory();
        return res;
      } else {
        throw new Error(res?.error || 'Manual SQL execution failed');
      }
    } catch (err) {
      setQueryError(err.message || 'SQL execution failed');
      throw err;
    } finally {
      setIsExecuting(false);
    }
  }, [loadHistory]);

  const clearHistory = useCallback(async () => {
    try {
      await clearHistoryAPI();
      setHistory([]);
      return true;
    } catch (err) {
      console.error('Failed to clear history:', err);
      return false;
    }
  }, []);

  const value = {
    queryInput,
    setQueryInput,
    isExecuting,
    isStreaming,
    milestones,
    activeStep,
    totalElapsedMs,
    currentResult,
    setCurrentResult,
    history,
    chatMessages,
    setChatMessages,
    activeTab,
    setActiveTab,
    queryError,
    lastTokenUsage,
    submitQuery,
    executeManualSql,
    clearHistory,
    loadHistory
  };

  return (
    <QueryContext.Provider value={value}>
      {children}
    </QueryContext.Provider>
  );
}

export function useQuery() {
  const context = useContext(QueryContext);
  if (!context) {
    throw new Error('useQuery must be used within a QueryProvider');
  }
  return context;
}
export default QueryContext;
