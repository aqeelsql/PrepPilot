import '../styles/App.css';
import '../pages-src/AuthPages.css';
import '../pages-src/LandingPage.css';
import Providers from './providers';

export const metadata = {
  title: 'PrepPilot - AI Interview Preparation',
  description:
    'PrepPilot is an AI-powered interview preparation platform with guided practice, mock interviews, and readable performance reports.',
  icons: {
    icon: '/favicon.ico',
  },
};

export const viewport = {
  width: 'device-width',
  initialScale: 1,
  themeColor: '#02a95c',
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
