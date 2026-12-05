import '../../styles/App.css';
import '../../styles/Admin.css';

export const metadata = {
  title: 'PrepPilot Admin',
  robots: { index: false, follow: false },
};

export default function AdminRootLayout({ children }) {
  return <div className="admin-root">{children}</div>;
}
