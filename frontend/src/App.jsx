import React from 'react';
import { BrowserRouter, Navigate, Outlet, Route, Routes } from 'react-router-dom';
import ErrorBoundary from './components/ErrorBoundary';
import Navbar from './components/Navbar';
import { AuthProvider } from './context/AuthContext';
import CreatePostPage from './pages/CreatePostPage';
import FeedPage from './pages/FeedPage';
import LoginPage from './pages/LoginPage';
import MapRoutePage from './pages/MapRoutePage';
import MyPostsPage from './pages/MyPostsPage';
import PostDetailPage from './pages/PostDetailPage';
import RegisterPage from './pages/RegisterPage';
import AdminLayout from './pages/admin/AdminLayout';
import AdminOverviewPage from './pages/admin/AdminOverviewPage';
import AdminPostsReportsPage from './pages/admin/AdminPostsReportsPage';
import AdminUsersCategoriesPage from './pages/admin/AdminUsersCategoriesPage';

const PublicLayout = () => (
  <div className="min-h-screen bg-[#f8fafc] text-[#0d1c2e] flex flex-col">
    <Navbar />
    <main className="flex-1 pb-14">
      <Outlet />
    </main>
    <footer className="bg-white border-t border-slate-200 py-5 px-4 text-center text-xs text-[#64748b]">
      <strong>TìmLại</strong> — Cổng tìm kiếm &amp; trao trả đồ thất lạc thông minh bằng AI
    </footer>
  </div>
);

function App() {
  return (
    <ErrorBoundary>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            {/* Standalone Auth Pages */}
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />

            {/* Citizen Portal (7 User Screens) */}
            <Route element={<PublicLayout />}>
              <Route path="/" element={<FeedPage />} />
              <Route path="/posts/new" element={<CreatePostPage />} />
              <Route path="/posts/:postId" element={<PostDetailPage />} />
              <Route path="/map" element={<MapRoutePage />} />
              <Route path="/my-posts" element={<MyPostsPage />} />
            </Route>

            {/* Admin Portal (3 Admin Screens) */}
            <Route path="/admin" element={<AdminLayout />}>
              <Route index element={<AdminOverviewPage />} />
              <Route path="posts" element={<AdminPostsReportsPage />} />
              <Route path="users" element={<AdminUsersCategoriesPage />} />
            </Route>

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </ErrorBoundary>
  );
}

export default App;
