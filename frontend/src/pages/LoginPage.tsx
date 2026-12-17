import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';
import { HttpApiError } from '../api/client';

export const LoginPage: React.FC = () => {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      await login(username.trim(), password);
      navigate('/');
    } catch (err) {
      if (err instanceof HttpApiError) {
        setError(`${err.message} (mã: ${err.code})`);
      } else {
        setError('Không thể đăng nhập. Vui lòng kiểm tra kết nối backend.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-wrapper">
      <div className="login-card">
        <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
          <h1 style={{ margin: 0, fontSize: 20, color: '#38bdf8' }}>CyberImmune SOC</h1>
          <span className="badge badge-sim">Simulation</span>
        </div>
        <p style={{ color: '#94a3b8', fontSize: 13, marginTop: 0 }}>
          Đăng nhập bằng tài khoản cục bộ (vai trò Viewer / Analyst / Admin) được tạo qua CLI.
        </p>
        {error && <div className="alert-error" role="alert">{error}</div>}
        <form onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="login-username">Tên đăng nhập</label>
            <input
              id="login-username"
              className="input"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="username"
              required
            />
          </div>
          <div className="field">
            <label htmlFor="login-password">Mật khẩu</label>
            <input
              id="login-password"
              type="password"
              className="input"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              required
            />
          </div>
          <button
            type="submit"
            className="btn btn-primary"
            style={{ width: '100%', marginTop: 8 }}
            disabled={submitting}
          >
            {submitting ? 'Đang xác thực...' : 'Đăng nhập'}
          </button>
        </form>
        <div style={{ marginTop: 14, fontSize: 11, color: '#94a3b8' }}>
          Tạo tài khoản mới: <code>scripts\create-user.ps1 -Username admin1 -Role admin</code>
        </div>
      </div>
    </div>
  );
};
