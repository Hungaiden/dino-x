import React, { useCallback, useEffect, useState } from 'react';
import {
  Loader2,
  Lock,
  Plus,
  Search,
  ShieldCheck,
  Tag,
  Trash2,
  Unlock,
  Users,
  X,
} from 'lucide-react';
import {
  createCategory,
  deleteCategory,
  getAdminCategories,
  getAdminUsers,
  updateAdminUser,
} from '../../api/client';

const AdminUsersCategoriesPage = () => {
  const [activeTab, setActiveTab] = useState('users'); // 'users' | 'categories'
  const [usersData, setUsersData] = useState({ total: 0, active_count: 0, locked_count: 0, items: [] });
  const [categories, setCategories] = useState([]);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState('');

  // Filters
  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState('');
  const [activeFilter, setActiveFilter] = useState('');

  // Create category modal
  const [catModalOpen, setCatModalOpen] = useState(false);
  const [catName, setCatName] = useState('');
  const [catNameVi, setCatNameVi] = useState('');
  const [catIcon, setCatIcon] = useState('');

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [uRes, cRes] = await Promise.all([
        getAdminUsers({
          role: roleFilter || undefined,
          is_active: activeFilter === '' ? undefined : activeFilter === 'true',
          search: search.trim() || undefined,
          limit: 50,
        }),
        getAdminCategories(),
      ]);
      setUsersData(uRes);
      setCategories(Array.isArray(cRes) ? cRes : []);
    } catch {
      setUsersData({ total: 0, active_count: 0, locked_count: 0, items: [] });
      setCategories([]);
    } finally {
      setLoading(false);
    }
  }, [roleFilter, activeFilter, search]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleToggleLock = async (userItem) => {
    try {
      await updateAdminUser(userItem.id, { is_active: !userItem.is_active });
      setNotice(
        userItem.is_active
          ? `Đã khóa tài khoản ${userItem.email}.`
          : `Đã mở khóa tài khoản ${userItem.email}.`
      );
      await loadAll();
    } catch (err) {
      setNotice(err?.response?.data?.detail || 'Không thể cập nhật trạng thái tài khoản.');
    }
  };

  const handleToggleRole = async (userItem) => {
    const nextRole = userItem.role === 'admin' ? 'user' : 'admin';
    try {
      await updateAdminUser(userItem.id, { role: nextRole });
      setNotice(`Đã chuyển vai trò ${userItem.email} sang ${nextRole}.`);
      await loadAll();
    } catch (err) {
      setNotice(err?.response?.data?.detail || 'Không thể đổi vai trò tài khoản.');
    }
  };

  const handleCreateCategory = async (e) => {
    e.preventDefault();
    try {
      await createCategory({
        name: catName.trim(),
        name_vi: catNameVi.trim(),
        icon: catIcon.trim() || null,
      });
      setCatModalOpen(false);
      setCatName('');
      setCatNameVi('');
      setCatIcon('');
      setNotice('Đã thêm danh mục đồ vật mới.');
      await loadAll();
    } catch (err) {
      setNotice(err?.response?.data?.detail || 'Không thể thêm danh mục.');
    }
  };

  const handleDeleteCategory = async (cat) => {
    if (!window.confirm(`Xóa danh mục "${cat.name_vi || cat.name}"?`)) return;
    try {
      await deleteCategory(cat.id);
      setNotice('Đã xóa danh mục.');
      await loadAll();
    } catch (err) {
      setNotice(err?.response?.data?.detail || 'Không thể xóa danh mục.');
    }
  };

  return (
    <div className="space-y-5">
      {/* Header matching Figma 1:3170 */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold text-[#0d1c2e]">
            Quản lý người dùng &amp; danh mục
          </h1>
          <p className="text-sm text-[#64748b] mt-0.5">
            Phân quyền tài khoản, khóa spam và cấu hình danh mục đồ vật phân loại AI.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setCatModalOpen(true)}
          className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#0f766e] hover:bg-[#005c55] text-white text-xs font-bold cursor-pointer"
        >
          <Plus size={15} /> Thêm danh mục mới
        </button>
      </div>

      {notice && (
        <div className="px-4 py-3 rounded-2xl bg-[#f0fdfa] border border-[#99f6e4] text-xs font-bold text-[#0f766e]">
          {notice}
        </div>
      )}

      {/* Tabs */}
      <div className="flex gap-2">
        <button
          type="button"
          onClick={() => setActiveTab('users')}
          className={`inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-xs font-bold cursor-pointer ${
            activeTab === 'users'
              ? 'bg-[#0f766e] text-white'
              : 'bg-white border border-slate-200 text-[#475569]'
          }`}
        >
          <Users size={15} /> Người dùng ({usersData.total})
        </button>
        <button
          type="button"
          onClick={() => setActiveTab('categories')}
          className={`inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-xs font-bold cursor-pointer ${
            activeTab === 'categories'
              ? 'bg-[#0f766e] text-white'
              : 'bg-white border border-slate-200 text-[#475569]'
          }`}
        >
          <Tag size={15} /> Danh mục đồ vật ({categories.length})
        </button>
      </div>

      {loading ? (
        <div className="py-16 flex justify-center">
          <Loader2 size={24} className="animate-spin text-[#0f766e]" />
        </div>
      ) : activeTab === 'users' ? (
        <div className="space-y-4">
          <div className="bg-white rounded-2xl border border-slate-200 p-4 flex flex-wrap items-center gap-3">
            <div className="relative flex-1 min-w-[220px]">
              <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#64748b]" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Tìm theo tên, email hoặc số điện thoại..."
                className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-200 text-xs"
              />
            </div>
            <select
              value={roleFilter}
              onChange={(e) => setRoleFilter(e.target.value)}
              className="px-3 py-2 rounded-xl border border-slate-200 text-xs font-semibold bg-white"
            >
              <option value="">Vai trò: Tất cả</option>
              <option value="user">Thành viên</option>
              <option value="admin">Quản trị viên</option>
            </select>
            <select
              value={activeFilter}
              onChange={(e) => setActiveFilter(e.target.value)}
              className="px-3 py-2 rounded-xl border border-slate-200 text-xs font-semibold bg-white"
            >
              <option value="">Trạng thái: Tất cả</option>
              <option value="true">Đang hoạt động ({usersData.active_count})</option>
              <option value="false">Đã khóa ({usersData.locked_count})</option>
            </select>
          </div>

          <div className="bg-white rounded-3xl border border-slate-200 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[#64748b] uppercase text-[11px]">
                  <th className="p-4">Người dùng</th>
                  <th className="p-4">Số điện thoại</th>
                  <th className="p-4">Vai trò</th>
                  <th className="p-4">Hoạt động</th>
                  <th className="p-4">Trạng thái</th>
                  <th className="p-4 text-right">Thao tác</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {usersData.items.map((u) => (
                  <tr key={u.id} className="hover:bg-slate-50">
                    <td className="p-4">
                      <div className="font-bold text-[#0d1c2e]">{u.full_name || 'Chưa đặt tên'}</div>
                      <div className="text-[11px] text-[#64748b]">{u.email}</div>
                    </td>
                    <td className="p-4 text-[#3e4947]">{u.phone || '—'}</td>
                    <td className="p-4">
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${
                          u.role === 'admin'
                            ? 'bg-[#eff4ff] text-blue-700'
                            : 'bg-slate-100 text-[#475569]'
                        }`}
                      >
                        {u.role === 'admin' ? 'Quản trị viên' : 'Thành viên'}
                      </span>
                    </td>
                    <td className="p-4 text-[#475569]">
                      {u.posts_count} tin đăng • {u.resolved_count} đã trao trả
                    </td>
                    <td className="p-4">
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${
                          u.is_active
                            ? 'bg-emerald-50 text-emerald-700'
                            : 'bg-red-50 text-[#dc2626]'
                        }`}
                      >
                        {u.is_active ? 'Đang hoạt động' : 'Đã khóa'}
                      </span>
                    </td>
                    <td className="p-4 text-right space-x-2 whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => handleToggleRole(u)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 font-bold text-[#3e4947] hover:border-[#0f766e] cursor-pointer"
                      >
                        <ShieldCheck size={12} /> {u.role === 'admin' ? 'Hạ User' : 'Lên Admin'}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleToggleLock(u)}
                        className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg font-bold cursor-pointer ${
                          u.is_active
                            ? 'bg-red-50 text-[#dc2626]'
                            : 'bg-[#f0fdfa] text-[#0f766e]'
                        }`}
                      >
                        {u.is_active ? <Lock size={12} /> : <Unlock size={12} />}
                        {u.is_active ? 'Khóa' : 'Mở khóa'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        /* Categories Grid */
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {categories.map((cat, idx) => (
            <div
              key={cat.id}
              className="bg-white rounded-2xl border border-slate-200 p-4 flex items-center justify-between gap-3"
            >
              <div className="space-y-1 min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-[11px] font-extrabold text-[#0f766e] bg-[#f0fdfa] px-2 py-0.5 rounded">
                    #{idx + 1}
                  </span>
                  <h3 className="text-sm font-extrabold text-[#0d1c2e] truncate">
                    {cat.name_vi || cat.name}
                  </h3>
                </div>
                <div className="text-xs text-[#64748b]">
                  Slug: <code className="text-[11px]">{cat.name}</code> •{' '}
                  <strong>{cat.active_posts_count}</strong> bài đang mở ({cat.total_posts_count}{' '}
                  tổng)
                </div>
              </div>
              <button
                type="button"
                onClick={() => handleDeleteCategory(cat)}
                className="p-2 rounded-xl border border-slate-200 text-[#64748b] hover:text-[#dc2626] cursor-pointer"
                title="Xóa danh mục"
              >
                <Trash2 size={14} />
              </button>
            </div>
          ))}
        </div>
      )}

      {/* Create Category Modal */}
      {catModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <form
            onSubmit={handleCreateCategory}
            className="bg-white rounded-3xl max-w-md w-full p-6 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-extrabold text-[#0d1c2e]">Thêm danh mục đồ vật mới</h3>
              <button type="button" onClick={() => setCatModalOpen(false)} className="cursor-pointer">
                <X size={18} />
              </button>
            </div>
            <div>
              <label className="block text-xs font-bold mb-1">Tên tiếng Việt</label>
              <input
                type="text"
                required
                value={catNameVi}
                onChange={(e) => setCatNameVi(e.target.value)}
                placeholder="VD: Thú cưng"
                className="w-full px-3.5 py-2 rounded-xl border border-slate-200 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-bold mb-1">Mã định danh (English slug)</label>
              <input
                type="text"
                required
                value={catName}
                onChange={(e) => setCatName(e.target.value)}
                placeholder="VD: pet"
                className="w-full px-3.5 py-2 rounded-xl border border-slate-200 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-bold mb-1">Icon (tùy chọn)</label>
              <input
                type="text"
                value={catIcon}
                onChange={(e) => setCatIcon(e.target.value)}
                placeholder="VD: paw-print"
                className="w-full px-3.5 py-2 rounded-xl border border-slate-200 text-sm"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setCatModalOpen(false)}
                className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-bold"
              >
                Hủy
              </button>
              <button
                type="submit"
                className="px-5 py-2 rounded-xl bg-[#0f766e] text-white text-xs font-bold cursor-pointer"
              >
                Tạo danh mục
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};

export default AdminUsersCategoriesPage;
