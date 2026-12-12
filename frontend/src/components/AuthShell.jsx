import { Link } from 'react-router-dom';
import { MapPin } from 'lucide-react';
import AuthShowcaseVisual from './AuthShowcaseVisual';
import './auth-pages.css';

const AuthShell = ({ mode, title, subtitle, children }) => (
  <main className={`auth-page auth-page--${mode}`}>
    <div className="auth-frame">
      <Link to="/" className="auth-brand" aria-label="TìmLại – về trang chủ">
        <MapPin size={40} strokeWidth={2.8} aria-hidden="true" />
        TìmLại
      </Link>
      <section className="auth-card" aria-labelledby="auth-title">
        <header>
          <h1 id="auth-title">{title}</h1>
          <p>{subtitle}</p>
        </header>
        {children}
      </section>
      <AuthShowcaseVisual mode={mode} />
    </div>
  </main>
);

export default AuthShell;
