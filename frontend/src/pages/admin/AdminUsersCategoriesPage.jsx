import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Loader2,
  Lock,
  Plus,
  RefreshCw,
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
  extractApiErrorMessage,
  getAdminCategories,
  getAdminUsers,
  updateAdminUser,
} from '../../api/client';
import Modal from '../../components/Modal';
import { useAuth } from '../../context/useAuth';

const PAGE_SIZE = 25;

const AdminUsersCategoriesPage = () => {
  const { user: currentAdmin } = useAuth();
  const [activeTab, setActiveTab] = useState('users'); // 'users' | 'categories'
  const [usersData, setUsersData] = useState({
    total: 0,
    active_count: 0,
    locked_count: 0,
    items: [],
  });
  const [categories, setCategories] = useState([]);
  const [loadedKey, setLoadedKey] = useState('');
  const [loadError, setLoadError] = useState('');
  const [notice, setNotice] = useState('');
  const [actionBusyId, setActionBusyId] = useState(null);

  // Filters + Pagination
  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState('');
  const [activeFilter, setActiveFilter] = useState('');
  const [page, setPage] = useState(0);
  const [reloadTick, setReloadTick] = useState(0);

  // Create category modal
  const [catModalOpen, setCatModalOpen] = useState(false);
  const [catName, setCatName] = useState('');
  const [catNameVi, setCatNameVi] = useState('');
  const [catIcon, setCatIcon] = useState('');
  const [catModalError, setCatModalError] = useState('');
  const [creatingCat, setCreatingCat] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setPage(0);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const requestKey = `${activeTab}|${roleFilter}|${activeFilter}|${debouncedSearch}|${page}|${reloadTick}`;

  useEffect(() => {
    let cancelled = false;
    const fetcher =
      activeTab === 'users'
        ? getAdminUsers({
            role: roleFilter || undefined,
            is_active: activeFilter === '' ? undefined : activeFilter === 'true',
            search: debouncedSearch || undefined,
            skip: page * PAGE_SIZE,
            limit: PAGE_SIZE,
          }).then((uRes) => {
            if (cancelled) return;
            const total = Number(uRes?.total ?? (uRes?.items || []).length);
            if (page > 0 && (uRes?.items || []).length === 0 && total > 0) {
              setPage(Math.max(0, Math.ceil(total / PAGE_SIZE) - 1));
              return;
            }
            setUsersData(uRes);
          })
        : getAdminCategories().then((cRes) => {
            if (!cancelled) setCategories(Array.isArray(cRes) ? cRes : []);
          });

    fetcher
      .then(() => {
        if (cancelled) return;
        setLoadError('');
        setLoadedKey(requestKey);
      })
      .catch((err) => {
        if (cancelled) return;
        setLoadError(extractApiErrorMessage(err, 'Không thể tải dữ liệu quản trị.'));
        setLoadedKey(requestKey);
      });

    return () => {
      cancelled = true;
    };
  }, [activeTab, roleFilter, activeFilter, debouncedSearch, page, requestKey]);

  const loading = loadedKey !== requestKey;
  const triggerReload = () => setReloadTick((t) => t + 1);

  const isSelf = (userItem) =>
    Boolean(currentAdmin && String(userItem.id) === String(currentAdmin.id));

  const handleToggleLock = async (userItem) => {
    if (isSelf(userItem)) return;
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
      triggerReload();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể cập nhật trạng thái tài khoản.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const handleToggleRole = async (userItem) => {
    if (isSelf(userItem)) return;
    const nextRole = userItem.role === 'admin' ? 'user' : 'admin';
    if (
      !window.confirm(
        `Chuyển vai trò tài khoản ${userItem.email} sang "${nextRole === 'admin' ? 'Quản trị viên' : 'Thành viên'}"?`
      )
    ) {
      return;
    }
    setActionBusyId(userItem.id);
    try {
      await updateAdminUser(userItem.id, { role: nextRole });
      setNotice(`Đã chuyển vai trò ${userItem.email} sang ${nextRole}.`);
      triggerReload();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể đổi vai trò tài khoản.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const handleCreateCategory = async (e) => {
    e.preventDefault();
    setCreatingCat(true);
    setCatModalError('');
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
      setCatModalError('');
      setNotice('Đã thêm danh mục đồ vật mới.');
      triggerReload();
    } catch (err) {
      setCatModalError(extractApiErrorMessage(err, 'Không thể thêm danh mục.'));
    } finally {
      setCreatingCat(false);
    }
  };

  const handleDeleteCategory = async (cat) => {
    if (!window.confirm(`Xóa danh mục "${cat.name_vi || cat.name}"?`)) return;
    setActionBusyId(cat.id);
    try {
      await deleteCategory(cat.id);
      setNotice('Đã xóa danh mục.');
      triggerReload();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể xóa danh mục.'));
    } finally {
      setActionBusyId(null);
    }
  };

  const totalUserPages = Math.max(1, Math.ceil((usersData.total || 0) / PAGE_SIZE));

  return (
    <div className="space-y-5">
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
          onClick={() => {
            setCatModalError('');
            setCatModalOpen(true);
          }}
          className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#0f766e] hover:bg-[#005c55] text-white text-xs font-bold cursor-pointer"
        >
          <Plus size={15} /> Thêm danh mục mới
        </button>
      </div>

      {notice && (
        <div className="px-4 py-3 rounded-2xl bg-[#f0fdfa] border border-[#99f6e4] text-xs font-bold text-[#0f766e] flex items-center justify-between gap-3">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice('')} className="cursor-pointer">
            <X size={15} />
          </button>
        </div>
      )}

      {loadError && (
        <div className="px-4 py-3 rounded-2xl bg-red-50 border border-red-200 text-xs font-bold text-[#dc2626] flex flex-wrap items-center justify-between gap-3">
          <span className="inline-flex items-center gap-1.5">
            <AlertTriangle size={15} /> {loadError}
          </span>
          <button
            type="button"
            onClick={triggerReload}
            className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-white border border-red-200 cursor-pointer"
          >
            <RefreshCw size={12} /> Thử lại
          </button>
        </div>
      )}

      {/* Tabs */}
      <div className="flex gap-2">
        <button
          type="button"
          onClick={() => {
            setActiveTab('users');
            setPage(0);
          }}
          className={`inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-xs font-bold cursor-pointer ${
            activeTab === 'users'
              ? 'bg-[#0f766e] text-white'
              : 'bg-white border border-slate-200 text-[#475569]'
          }`}
        >
          <Users size={15} /> Người dùng {activeTab === 'users' ? `(${usersData.total})` : ''}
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
          <Tag size={15} /> Danh mục đồ vật{' '}
          {activeTab === 'categories' ? `(${categories.length})` : ''}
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
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Tìm theo tên, email hoặc số điện thoại..."
                className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-200 text-xs"
              />
            </div>
            <select
              value={roleFilter}
              onChange={(e) => {
                setRoleFilter(e.target.value);
                setPage(0);
              }}
              className="px-3 py-2 rounded-xl border border-slate-200 text-xs font-semibold bg-white"
            >
              <option value="">Vai trò: Tất cả</option>
              <option value="user">Thành viên</option>
              <option value="admin">Quản trị viên</option>
            </select>
            <select
              value={activeFilter}
              onChange={(e) => {
                setActiveFilter(e.target.value);
                setPage(0);
              }}
              className="px-3 py-2 rounded-xl border border-slate-200 text-xs font-semibold bg-white"
            >
              <option value="">Trạng thái: Tất cả</option>
              <option value="true">Đang hoạt động ({usersData.active_count})</option>
              <option value="false">Đã khóa ({usersData.locked_count})</option>
            </select>
          </div>

          <div className="bg-white rounded-3xl border border-slate-200 overflow-x-auto">
            {usersData.items.length === 0 ? (
              <div className="p-10 text-center text-sm text-[#64748b]">
                Không tìm thấy người dùng phù hợp.
              </div>
            ) : (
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
                  {usersData.items.map((u) => {
                    const selfAccount = isSelf(u);
                    return (
                      <tr key={u.id} className="hover:bg-slate-50">
                        <td className="p-4">
                          <div className="font-bold text-[#0d1c2e]">
                            {u.full_name || 'Chưa đặt tên'}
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
                          {selfAccount ? (
                            <span className="inline-flex items-center px-2.5 py-1 rounded-lg bg-[#f0fdfa] border border-[#99f6e4] text-[11px] font-bold text-[#0f766e]">
                              Tài khoản của bạn
                            </span>
                          ) : (
                            <>
                              <button
                                type="button"
                                disabled={actionBusyId === u.id}
                                onClick={() => handleToggleRole(u)}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 font-bold text-[#3e4947] hover:border-[#0f766e] disabled:opacity-50 cursor-pointer"
                              >
                                <ShieldCheck size={12} />{' '}
                                {u.role === 'admin' ? 'Hạ User' : 'Lên Admin'}
                              </button>
                              <button
                                type="button"
                                disabled={actionBusyId === u.id}
                                onClick={() => handleToggleLock(u)}
                                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg font-bold disabled:opacity-50 cursor-pointer ${
                                  u.is_active
                                    ? 'bg-red-50 text-[#dc2626]'
                                    : 'bg-[#f0fdfa] text-[#0f766e]'
                                }`}
                              >
                                {u.is_active ? <Lock size={12} /> : <Unlock size={12} />}
                                {u.is_active ? 'Khóa' : 'Mở khóa'}
                              </button>
                            </>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>

          {totalUserPages > 1 && (
            <div className="flex items-center justify-between pt-1">
              <span className="text-xs text-[#64748b]">
                Trang {page + 1} / {totalUserPages} ({usersData.total} người dùng)
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={page === 0 || loading}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl border border-slate-200 bg-white text-xs font-bold text-[#3e4947] disabled:opacity-40 cursor-pointer"
                >
                  <ChevronLeft size={14} /> Trước
                </button>
                <button
                  type="button"
                  disabled={page + 1 >= totalUserPages || loading}
                  onClick={() => setPage((p) => Math.min(totalUserPages - 1, p + 1))}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl border border-slate-200 bg-white text-xs font-bold text-[#3e4947] disabled:opacity-40 cursor-pointer"
                >
                  Sau <ChevronRight size={14} />
                </button>
              </div>
            </div>
          )}
        </div>
      ) : (
        /* Categories Grid */
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {categories.length === 0 ? (
            <div className="sm:col-span-2 lg:col-span-3 bg-white rounded-3xl border border-slate-200 p-10 text-center text-sm text-[#64748b]">
              Chưa có danh mục đồ vật nào.
            </div>
          ) : (
            categories.map((cat, idx) => (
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
                  disabled={actionBusyId === cat.id}
                  onClick={() => handleDeleteCategory(cat)}
                  className="p-2 rounded-xl border border-slate-200 text-[#64748b] hover:text-[#dc2626] disabled:opacity-50 cursor-pointer"
                  title="Xóa danh mục"
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))
          )}
        </div>
      )}

      {/* Accessible Create Category Modal */}
      <Modal
        open={catModalOpen}
        onClose={() => {
          setCatModalOpen(false);
          setCatModalError('');
        }}
        title="Thêm danh mục đồ vật mới"
      >
        {catModalError && (
          <div className="px-3.5 py-2.5 rounded-xl bg-red-50 border border-red-200 text-xs font-semibold text-[#dc2626]">
            {catModalError}
          </div>
        )}
        <form onSubmit={handleCreateCategory} className="space-y-4">
          <div>
            <label className="block text-xs font-bold mb-1">Tên tiếng Việt</label>
            <input
              type="text"
              required
              minLength={2}
              maxLength={80}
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
              minLength={2}
              maxLength={60}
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
              maxLength={60}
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
              disabled={creatingCat}
              className="px-5 py-2 rounded-xl bg-[#0f766e] hover:bg-[#005c55] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
            >
              {creatingCat ? 'Đang tạo...' : 'Tạo danh mục'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

export default AdminUsersCategoriesPage;
