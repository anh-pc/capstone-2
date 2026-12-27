import React from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';

const NAV_ITEMS = [
  { to: '/', label: 'Tổng quan', end: true },
  { to: '/topology', label: 'Bản đồ mạng' },
  { to: '/simulation', label: 'Mô phỏng' },
  { to: '/layers', label: 'Cấu hình layer' },
  { to: '/training', label: 'Huấn luyện' },
  { to: '/memory', label: 'Bộ nhớ' },
  { to: '/approvals', label: 'Phê duyệt' },
  { to: '/ai', label: 'Trợ lý AI' },
  { to: '/experiments', label: 'Thí nghiệm' },
  { to: '/compare', label: 'So sánh Run' },
  { to: '/presentation', label: 'Trình chiếu' },
  { to: '/audit', label: 'Nhật ký' },
];

export const Layout: React.FC = () => {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  return (
    <div className="app-shell">
      <a href="#main-content" className="skip-link">
        Chuyển tới nội dung chính
      </a>
      <aside className="sidebar" aria-label="Điều hướng chính">
        <div className="brand">
          <h1>CyberImmune</h1>
          <div className="brand-sub">Phòng thủ thích nghi RL + Bộ nhớ</div>
        </div>
        <nav className="sidebar-nav">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className="main-area">
        <header className="topbar">
          <div className="row">
            <span className="badge badge-sim" data-testid="mode-label">
              Simulation / Mô phỏng
            </span>
            <span style={{ color: '#94a3b8', fontSize: 12 }}>
              Môi trường giả lập an toàn • Không tác động host thật
            </span>
          </div>
          <div className="row">
            {user && (
              <>
                <span style={{ fontSize: 13 }}>
                  <strong>{user.username}</strong>
                </span>
                <span className="badge badge-muted">{user.role}</span>
                <button type="button" className="btn btn-sm" onClick={handleLogout}>
                  Đăng xuất
                </button>
              </>
            )}
          </div>
        </header>
        <main id="main-content" className="content" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div>
  );
};
