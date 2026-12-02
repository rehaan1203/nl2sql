'use client';

import React from 'react';
import { ThemeProvider } from 'next-themes';
import { DatabaseProvider } from '@/context/DatabaseContext';
import { QueryProvider } from '@/context/QueryContext';
import ToastProvider from '@/components/shared/ToastProvider';

export function Providers({ children }) {
  return (
    <ThemeProvider attribute="class" defaultTheme="system" enableSystem>
      <DatabaseProvider>
        <QueryProvider>
          <ToastProvider />
          {children}
        </QueryProvider>
      </DatabaseProvider>
    </ThemeProvider>
  );
}
export default Providers;
