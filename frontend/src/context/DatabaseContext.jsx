'use client';

import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import { 
  fetchSchema as fetchSchemaAPI, 
  getDatabaseInfo, 
  fetchDatabases, 
  resetDatabase as resetDatabaseAPI,
  deleteTable as deleteTableAPI
} from '@/lib/api-client';

const DatabaseContext = createContext(null);

export function DatabaseProvider({ children }) {
  const [schema, setSchema] = useState(null);
  const [activeTable, setActiveTable] = useState(null);
  const [activeDbInfo, setActiveDbInfo] = useState({
    database_name: 'Default Database',
    tables_count: 0,
    tables: []
  });
  const [uploadedDatabases, setUploadedDatabases] = useState([]);
  const [isLoadingSchema, setIsLoadingSchema] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [error, setError] = useState(null);

  const fetchSchema = useCallback(async () => {
    setIsLoadingSchema(true);
    setError(null);
    try {
      const data = await fetchSchemaAPI();
      setSchema(data);
      if (data && data.tables && data.tables.length > 0 && !activeTable) {
        // preserve active table if still in schema
        setActiveTable((prev) => {
          const exists = data.tables.some((t) => t.name === prev);
          return exists ? prev : data.tables[0].name;
        });
      }
      return data;
    } catch (err) {
      console.error('Failed to fetch schema:', err);
      setError(err.message || 'Failed to fetch schema');
      return null;
    } finally {
      setIsLoadingSchema(false);
    }
  }, [activeTable]);

  const refreshDatabaseInfo = useCallback(async () => {
    try {
      const [info, list] = await Promise.allSettled([
        getDatabaseInfo(),
        fetchDatabases()
      ]);
      if (info.status === 'fulfilled' && info.value) {
        setActiveDbInfo(info.value);
      }
      if (list.status === 'fulfilled' && list.value) {
        setUploadedDatabases(list.value.databases || []);
      }
    } catch (err) {
      console.warn('Failed to refresh db info:', err);
    }
  }, []);

  const resetToDefault = useCallback(async () => {
    setIsLoadingSchema(true);
    try {
      await resetDatabaseAPI();
      setActiveTable(null);
      await Promise.all([fetchSchema(), refreshDatabaseInfo()]);
      return true;
    } catch (err) {
      setError(err.message || 'Failed to reset database');
      return false;
    } finally {
      setIsLoadingSchema(false);
    }
  }, [fetchSchema, refreshDatabaseInfo]);

  const deleteTable = useCallback(async (tableName) => {
    try {
      const res = await deleteTableAPI(tableName);
      if (res && res.success) {
        await Promise.all([fetchSchema(), refreshDatabaseInfo()]);
        return true;
      }
      return false;
    } catch (err) {
      setError(err.message || `Failed to delete table ${tableName}`);
      return false;
    }
  }, [fetchSchema, refreshDatabaseInfo]);

  useEffect(() => {
    fetchSchema();
    refreshDatabaseInfo();
  }, []);

  const value = {
    schema,
    activeTable,
    setActiveTable,
    activeDbInfo,
    uploadedDatabases,
    isLoadingSchema,
    isUploading,
    setIsUploading,
    error,
    fetchSchema,
    refreshDatabaseInfo,
    resetToDefault,
    deleteTable
  };

  return (
    <DatabaseContext.Provider value={value}>
      {children}
    </DatabaseContext.Provider>
  );
}

export function useDatabase() {
  const context = useContext(DatabaseContext);
  if (!context) {
    throw new Error('useDatabase must be used within a DatabaseProvider');
  }
  return context;
}
export default DatabaseContext;
