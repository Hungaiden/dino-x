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
} from 'lucide-react';
import {
  createCategory,
  deleteCategory,
  extractApiErrorMessage,
  getAdminCategories,
  getAdminUsers,
  updateAdminUser,
} from '../../api/client';
import Modal from '../../components/Modal';
import { useAuth } from '../../context/useAuth';

const USERS_PAGE_SIZE = 25;

const AdminUsersCategoriesPage = () => {
  const { user: currentUser } = useAuth();
  const [activeTab, setActiveTab] = useState('users'); // 'users' | 'categories'
  const [usersData, setUsersData] = useState({ total: 0, active_count: 0, locked_count: 0, items: [] });
  const [usersPage, setUsersPage] = useState(1);
  const [categories, setCategories] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [actionBusyId, setActionBusyId] = useState(null);
  const [notice, setNotice] = useState('');

  // Filters
  const [search, setSearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState('');
  const [activeFilter, setActiveFilter] = useState('');

  // Create category modal
  const [catModalOpen, setCatModalOpen] = useState(false);
  const [catName, setCatName] = useState('');
  const [catNameVi, setCatNameVi] = useState('');
  const [catIcon, setCatIcon] = useState('');

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim());
      setUsersPage(1);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [search]);

  const loadCategories = useCallback(async () => {
    try {
      const cRes = await getAdminCategories();
      setCategories(Array.isArray(cRes) ? cRes : []);
    } catch {
      setCategories([]);
    }
  }, []);

  const loadUsers = useCallback(async () => {
    setLoading(true);
    setLoadError('');
    try {
      const uRes = await getAdminUsers({
        role: roleFilter || undefined,
        is_active: activeFilter === '' ? undefined : activeFilter === 'true',
        search: debouncedSearch || undefined,
        skip: (usersPage - 1) * USERS_PAGE_SIZE,
        limit: USERS_PAGE_SIZE,
      });
      setUsersData(uRes);
    } catch (err) {
      setLoadError(extractApiErrorMessage(err, 'Không thể tải danh sách người dùng.'));
      setUsersData({ total: 0, active_count: 0, locked_count: 0, items: [] });
    } finally {
      setLoading(false);
    }
  }, [roleFilter, activeFilter, debouncedSearch, usersPage]);

  useEffect(() => {
    let cancelled = false;
    Promise.resolve().then(() => {
      if (!cancelled) loadCategories();
    });
    return () => {
      cancelled = true;
    };
  }, [loadCategories]);

  useEffect(() => {
    let cancelled = false;
    Promise.resolve().then(() => {
      if (!cancelled) loadUsers();
    });
    return () => {
      cancelled = true;
    };
  }, [loadUsers]);

  const handleToggleLock = async (userItem) => {
    const verb = userItem.is_active ? 'khóa' : 'mở khóa';
    if (!window.confirm(`Bạn chắc chắn muốn ${verb} tài khoản ${userItem.email}?`)) return;
    setActionBusyId(userItem.id);
    try {
      await updateAdminUser(userItem.id, { is_active: !userItem.is_active });
      setNotice(
        userItem.is_active
          ? `Đã khóa tài khoản ${userItem.email}.`
          : `Đã mở khóa tài khoản ${userItem.email}.`
      );
      await loadUsers();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể cập nhật trạng thái tài khoản.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const handleToggleRole = async (userItem) => {
    const nextRole = userItem.role === 'admin' ? 'user' : 'admin';
    if (
      !window.confirm(
        `Chuyển vai trò của ${userItem.email} sang ${nextRole === 'admin' ? 'Quản trị viên' : 'Thành viên'}?`
      )
    ) {
      return;
    }
    setActionBusyId(userItem.id);
    try {
      await updateAdminUser(userItem.id, { role: nextRole });
      setNotice(`Đã chuyển vai trò ${userItem.email} sang ${nextRole}.`);
      await loadUsers();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể đổi vai trò tài khoản.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const handleCreateCategory = async (e) => {
    e.preventDefault();
    setActionBusyId('create-cat');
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
      await loadCategories();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể thêm danh mục.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const handleDeleteCategory = async (cat) => {
    if (!window.confirm(`Xóa danh mục "${cat.name_vi || cat.name}"?`)) return;
    setActionBusyId(cat.id);
    try {
      await deleteCategory(cat.id);
      setNotice('Đã xóa danh mục.');
      await loadCategories();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể xóa danh mục.'));
    } finally {
      setActionBusyId(null);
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

      {loadError && (
        <div className="px-4 py-3 rounded-2xl bg-red-50 border border-red-200 text-xs font-bold text-[#dc2626] flex items-center justify-between gap-2">
          <span>{loadError}</span>
          <button
            type="button"
            onClick={loadUsers}
            className="px-3 py-1 rounded-lg bg-[#dc2626] text-white cursor-pointer"
          >
            Thử lại
          </button>
        </div>
      )}

      {notice && (
        <div className="px-4 py-3 rounded-2xl bg-[#f0fdfa] border border-[#99f6e4] text-xs font-bold text-[#0f766e] flex items-center justify-between gap-2">
          <span>{notice}</span>
          <button
            type="button"
            onClick={() => setNotice('')}
            className="text-[#0f766e] hover:opacity-70 cursor-pointer"
          >
            Đóng
          </button>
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
                {usersData.items.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="p-10 text-center text-xs text-[#64748b]">
                      Không tìm thấy người dùng phù hợp.
                    </td>
                  </tr>
                ) : (
                  usersData.items.map((u) => {
                    const isSelf = currentUser && String(currentUser.id) === String(u.id);
                    const isBusy = actionBusyId === u.id;
                    return (
                      <tr key={u.id} className="hover:bg-slate-50">
                        <td className="p-4">
                          <div className="font-bold text-[#0d1c2e]">
                            {u.full_name || 'Chưa đặt tên'}
                            {isSelf && (
                              <span className="ml-1.5 text-[10px] font-bold text-[#0f766e]">
                                (Bạn)
                              </span>
                            )}
                          </div>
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
                            disabled={isSelf || isBusy}
                            onClick={() => handleToggleRole(u)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 font-bold text-[#3e4947] hover:border-[#0f766e] disabled:opacity-40 cursor-pointer"
                          >
                            <ShieldCheck size={12} />{' '}
                            {u.role === 'admin' ? 'Hạ User' : 'Lên Admin'}
                          </button>
                          <button
                            type="button"
                            disabled={isSelf || isBusy}
                            onClick={() => handleToggleLock(u)}
                            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg font-bold disabled:opacity-40 cursor-pointer ${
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
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
          {usersData.total > USERS_PAGE_SIZE && (
            <div className="flex items-center justify-between bg-white rounded-2xl border border-slate-200 px-4 py-3 text-xs font-semibold text-[#475569]">
              <span>
                Trang {usersPage} / {Math.ceil(usersData.total / USERS_PAGE_SIZE)} ({usersData.total}{' '}
                tài khoản)
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={usersPage <= 1}
                  onClick={() => setUsersPage((p) => Math.max(1, p - 1))}
                  className="px-3 py-1.5 rounded-xl border border-slate-200 disabled:opacity-40 cursor-pointer"
                >
                  Trang trước
                </button>
                <button
                  type="button"
                  disabled={usersPage >= Math.ceil(usersData.total / USERS_PAGE_SIZE)}
                  onClick={() => setUsersPage((p) => p + 1)}
                  className="px-3 py-1.5 rounded-xl border border-slate-200 disabled:opacity-40 cursor-pointer"
                >
                  Trang sau
                </button>
              </div>
            </div>
          )}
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
      <Modal
        open={catModalOpen}
        onClose={() => setCatModalOpen(false)}
        title="Thêm danh mục đồ vật mới"
      >
        <form onSubmit={handleCreateCategory} className="space-y-4">
          <div>
            <label htmlFor="cat-name-vi" className="block text-xs font-bold mb-1">
              Tên tiếng Việt
            </label>
            <input
              id="cat-name-vi"
              type="text"
              required
              maxLength={100}
              value={catNameVi}
              onChange={(e) => setCatNameVi(e.target.value)}
              placeholder="VD: Thú cưng"
              className="w-full px-3.5 py-2 rounded-xl border border-slate-200 text-sm"
            />
          </div>
          <div>
            <label htmlFor="cat-slug" className="block text-xs font-bold mb-1">
              Mã định danh (English slug)
            </label>
            <input
              id="cat-slug"
              type="text"
              required
              maxLength={100}
              value={catName}
              onChange={(e) => setCatName(e.target.value)}
              placeholder="VD: pet"
              className="w-full px-3.5 py-2 rounded-xl border border-slate-200 text-sm"
            />
          </div>
          <div>
            <label htmlFor="cat-icon" className="block text-xs font-bold mb-1">
              Icon (tùy chọn)
            </label>
            <input
              id="cat-icon"
              type="text"
              maxLength={50}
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
              className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-bold cursor-pointer"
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
      </Modal>
    </div>
  );
};

export default AdminUsersCategoriesPage;
