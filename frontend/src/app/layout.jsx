import './globals.css';
import { Providers } from './providers';

export const metadata = {
  title: 'NL2SQL Generator',
  description: 'Natural Language to SQL Generator Tool with 6-Stage CRAG Knowledge Engine',
  icons: {
    icon: '/favicon.svg',
  },
};

export default function RootLayout({ children }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="font-sans min-h-screen bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100 antialiased selection:bg-blue-500/20 selection:text-blue-500">
        <Providers>
          {children}
        </Providers>
      </body>
    </html>
  );
}
