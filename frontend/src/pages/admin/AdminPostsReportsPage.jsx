import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CreditCard,
  Download,
  ExternalLink,
  EyeOff,
  Loader2,
  RefreshCw,
  Search,
  ShieldAlert,
  Trash2,
  X,
} from 'lucide-react';
import {
  bulkUpdatePostStatus,
  deletePost,
  downloadAdminPostsCsv,
  extractApiErrorMessage,
  getAdminReports,
  getCategories,
  listPosts,
  reviewAdminReport,
} from '../../api/client';
import SafeImage from '../../components/SafeImage';
import {
  CARD_TYPE_LABELS,
  POST_STATUS_LABELS,
  REPORT_REASON_LABELS,
  formatRelativeTime,
  formatShortCode,
} from '../../utils/formatters';

const PAGE_SIZE = 25;

const AdminPostsReportsPage = () => {
  const [tab, setTab] = useState('reports'); // 'reports' | 'active' | 'closed' | 'resolved'
  const [categories, setCategories] = useState([]);
  const [postType, setPostType] = useState('');
  const [categoryId, setCategoryId] = useState('');
  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [page, setPage] = useState(0);
  const [reloadTick, setReloadTick] = useState(0);

  const [reports, setReports] = useState([]);
  const [reportsTotal, setReportsTotal] = useState(0);
  const [pendingReportsCount, setPendingReportsCount] = useState(0);
  const [selectedReport, setSelectedReport] = useState(null);

  const [posts, setPosts] = useState([]);
  const [postsTotal, setPostsTotal] = useState(0);
  const [selectedPostIds, setSelectedPostIds] = useState([]);
  const [loadedKey, setLoadedKey] = useState('');
  const [loadError, setLoadError] = useState('');
  const [notice, setNotice] = useState('');
  const [exporting, setExporting] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setPage(0);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    getCategories()
      .then((d) => setCategories(Array.isArray(d) ? d : []))
      .catch(() => setCategories([]));
  }, []);

  const requestKey = `${tab}|${postType}|${categoryId}|${debouncedSearch}|${page}|${reloadTick}`;

  useEffect(() => {
    let cancelled = false;
    const params = {
      post_type: postType || undefined,
      category_id: categoryId || undefined,
      search: debouncedSearch || undefined,
      skip: page * PAGE_SIZE,
      limit: PAGE_SIZE,
    };

    const fetcher =
      tab === 'reports'
        ? getAdminReports(params).then((repRes) => {
            if (cancelled) return;
            const repItems = repRes.items || [];
            const repTotal = Number(repRes.total ?? repItems.length);
            if (page > 0 && repItems.length === 0 && repTotal > 0) {
              setPage(Math.max(0, Math.ceil(repTotal / PAGE_SIZE) - 1));
              return;
            }
            setReports(repItems);
            setReportsTotal(repTotal);
            setPendingReportsCount(Number(repRes.pending_count ?? 0));
          })
        : listPosts({ ...params, status: tab }).then((postRes) => {
            if (cancelled) return;
            const postItems = postRes.items || [];
            const postTotal = Number(postRes.total ?? postItems.length);
            if (page > 0 && postItems.length === 0 && postTotal > 0) {
              setPage(Math.max(0, Math.ceil(postTotal / PAGE_SIZE) - 1));
              return;
            }
            setPosts(postItems);
            setPostsTotal(postTotal);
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
  }, [tab, postType, categoryId, debouncedSearch, page, requestKey]);

  const loading = loadedKey !== requestKey;
  const triggerReload = () => setReloadTick((t) => t + 1);

  const handleExportCsv = async () => {
    setExporting(true);
    try {
      await downloadAdminPostsCsv();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể xuất báo cáo CSV. Vui lòng thử lại.'));
    } finally {
      setExporting(false);
    }
  };

  const handleReviewReport = async (reportId, action) => {
    setActionBusy(true);
    try {
      await reviewAdminReport(reportId, action);
      setNotice(
        action === 'hide_post'
          ? 'Đã ẩn bài viết vi phạm (chuyển trạng thái closed).'
          : 'Đã đánh dấu báo cáo là an toàn.'
      );
      setSelectedReport(null);
      triggerReload();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Lỗi khi duyệt báo cáo.'));
    } finally {
      setActionBusy(false);
    }
  };

  const handleBulkStatus = async (status) => {
    if (selectedPostIds.length === 0) return;
    if (
      !window.confirm(
        `Chuyển ${selectedPostIds.length} bài đăng đã chọn sang trạng thái "${POST_STATUS_LABELS[status]}"?`
      )
    ) {
      return;
    }
    setActionBusy(true);
    try {
      const res = await bulkUpdatePostStatus(selectedPostIds, status);
      setNotice(
        `Đã cập nhật ${res.updated_count} bài đăng sang trạng thái ${POST_STATUS_LABELS[status]}.`
      );
      setSelectedPostIds([]);
      triggerReload();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể cập nhật hàng loạt.'));
    } finally {
      setActionBusy(false);
    }
  };

  const handleDeletePost = async (postId) => {
    if (!window.confirm('Xóa vĩnh viễn bài đăng này khỏi hệ thống?')) return;
    setActionBusy(true);
    try {
      await deletePost(postId);
      setNotice('Đã xóa bài đăng.');
      setSelectedPostIds((prev) => prev.filter((id) => id !== postId));
      triggerReload();
    } catch (err) {
      setNotice(extractApiErrorMessage(err, 'Không thể xóa bài đăng.'));
    } finally {
      setActionBusy(false);
    }
  };

  const toggleSelectPost = (id) => {
    setSelectedPostIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const allCurrentSelected =
    posts.length > 0 && posts.every((p) => selectedPostIds.includes(p.id));

  const toggleSelectAllPosts = () => {
    if (allCurrentSelected) {
      setSelectedPostIds([]);
    } else {
      setSelectedPostIds(posts.map((p) => p.id));
    }
  };

  const activeTotal = tab === 'reports' ? reportsTotal : postsTotal;
  const totalPages = Math.max(1, Math.ceil(activeTotal / PAGE_SIZE));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold text-[#0d1c2e]">Quản lý bài đăng &amp; báo cáo</h1>
          <p className="text-sm text-[#64748b] mt-0.5">
            Kiểm duyệt báo cáo vi phạm, rà soát thông tin thẻ nhạy cảm và xử lý bài đăng hàng loạt.
          </p>
        </div>
        <button
          type="button"
          disabled={exporting}
          onClick={handleExportCsv}
          className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#0f766e] hover:bg-[#005c55] disabled:opacity-60 text-white text-xs font-bold cursor-pointer"
        >
          <Download size={14} /> {exporting ? 'Đang xuất...' : 'Xuất danh sách CSV'}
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

      {/* Tabs + Filters */}
      <div className="bg-white rounded-2xl border border-slate-200 p-4 space-y-3">
        <div className="flex flex-wrap gap-2">
          {[
            { id: 'reports', label: `Báo cáo vi phạm (${pendingReportsCount} chờ xử lý)` },
            { id: 'active', label: 'Bài đang hoạt động' },
            { id: 'closed', label: 'Đã ẩn vi phạm / Đóng' },
            { id: 'resolved', label: 'Tin đã trao trả xong' },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => {
                setTab(t.id);
                setPage(0);
                setSelectedPostIds([]);
                setSelectedReport(null);
              }}
              className={`px-3.5 py-2 rounded-xl text-xs font-bold cursor-pointer ${
                tab === t.id
                  ? 'bg-[#0f766e] text-white'
                  : 'bg-slate-100 text-[#475569] hover:text-[#0d1c2e]'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative flex-1 min-w-[220px]">
            <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#64748b]" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Tìm theo tiêu đề, địa chỉ, nội dung báo cáo..."
              className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-200 text-xs"
            />
          </div>
          <select
            value={postType}
            onChange={(e) => {
              setPostType(e.target.value);
              setPage(0);
            }}
            className="px-3 py-2 rounded-xl border border-slate-200 text-xs font-semibold bg-white"
          >
            <option value="">Loại tin: Tất cả</option>
            <option value="lost">Báo mất</option>
            <option value="found">Nhặt được</option>
          </select>
          <select
            value={categoryId}
            onChange={(e) => {
              setCategoryId(e.target.value);
              setPage(0);
            }}
            className="px-3 py-2 rounded-xl border border-slate-200 text-xs font-semibold bg-white"
          >
            <option value="">Danh mục: Tất cả</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name_vi || c.name}
              </option>
            ))}
          </select>
        </div>

        {tab !== 'reports' && selectedPostIds.length > 0 && (
          <div className="pt-2 border-t border-slate-100 flex flex-wrap items-center gap-2 text-xs">
            <span className="font-bold text-[#0d1c2e]">Đã chọn {selectedPostIds.length} bài:</span>
            <button
              type="button"
              disabled={actionBusy}
              onClick={() => handleBulkStatus('closed')}
              className="px-3 py-1.5 rounded-lg bg-[#dc2626] disabled:opacity-50 text-white font-bold cursor-pointer"
            >
              Ẩn đã chọn
            </button>
            <button
              type="button"
              disabled={actionBusy}
              onClick={() => handleBulkStatus('active')}
              className="px-3 py-1.5 rounded-lg bg-[#0f766e] disabled:opacity-50 text-white font-bold cursor-pointer"
            >
              Đánh dấu an toàn / Mở lại
            </button>
          </div>
        )}
      </div>

      {loading ? (
        <div className="py-16 flex justify-center">
          <Loader2 size={24} className="animate-spin text-[#0f766e]" />
        </div>
      ) : tab === 'reports' ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          <div className="lg:col-span-7 bg-white rounded-3xl border border-slate-200 overflow-hidden">
            {reports.length === 0 ? (
              <div className="p-10 text-center text-sm text-[#64748b]">
                Không có báo cáo vi phạm nào phù hợp.
              </div>
            ) : (
              <div className="divide-y divide-slate-100">
                {reports.map((rep) => (
                  <button
                    key={rep.id}
                    type="button"
                    onClick={() => setSelectedReport(rep)}
                    className={`w-full p-4 text-left hover:bg-slate-50 transition-colors flex items-start justify-between gap-3 cursor-pointer ${
                      selectedReport?.id === rep.id ? 'bg-[#f0fdfa]' : ''
                    }`}
                  >
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`px-2 py-0.5 rounded-md text-[10px] font-extrabold uppercase ${
                            rep.status === 'pending'
                              ? 'bg-red-100 text-[#dc2626]'
                              : rep.status === 'resolved_hidden'
                                ? 'bg-slate-200 text-slate-700'
                                : 'bg-emerald-100 text-emerald-700'
                          }`}
                        >
                          {rep.status === 'pending'
                            ? 'Chờ xử lý'
                            : rep.status === 'resolved_hidden'
                              ? 'Đã ẩn bài'
                              : 'Đã bỏ qua'}
                        </span>
                        <span className="text-[11px] font-bold text-[#dc2626]">
                          {REPORT_REASON_LABELS[rep.reason] || rep.reason}
                        </span>
                        <span className="text-[11px] text-[#64748b]">
                          {formatRelativeTime(rep.created_at)}
                        </span>
                      </div>
                      <div className="text-sm font-bold text-[#0d1c2e] line-clamp-1">
                        {rep.post?.title || 'Bài đăng không tồn tại'}
                      </div>
                      <div className="text-xs text-[#64748b]">
                        Báo cáo bởi: {rep.reporter_name} • {formatShortCode(rep.post?.id)}
                      </div>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Right Violation Inspector Drawer */}
          <div className="lg:col-span-5 bg-white rounded-3xl border border-slate-200 p-5 space-y-4">
            {!selectedReport ? (
              <div className="py-12 text-center text-xs text-[#64748b]">
                Chọn một báo cáo bên trái để xem chi tiết vi phạm, ảnh đính kèm và dữ liệu OCR thẻ.
              </div>
            ) : (
              <>
                <div className="flex items-center justify-between gap-2">
                  <h2 className="text-base font-extrabold text-[#0d1c2e] flex items-center gap-1.5">
                    <ShieldAlert size={17} className="text-[#dc2626]" />
                    Chi tiết vi phạm {formatShortCode(selectedReport.post?.id)}
                  </h2>
                  <span className="text-xs text-[#64748b]">
                    {formatRelativeTime(selectedReport.created_at)}
                  </span>
                </div>

                {selectedReport.post?.id && (
                  <div className="flex items-center justify-between gap-2 p-3 rounded-2xl bg-slate-50 border border-slate-200 text-xs">
                    <span className="font-bold text-[#0d1c2e] line-clamp-1">
                      {selectedReport.post.title}
                    </span>
                    <Link
                      to={`/posts/${selectedReport.post.id}`}
                      className="inline-flex items-center gap-1 font-bold text-[#0f766e] hover:underline shrink-0"
                    >
                      Xem bài <ExternalLink size={12} />
                    </Link>
                  </div>
                )}

                <div className="p-3.5 rounded-2xl bg-red-50 border border-red-200 text-xs text-red-950 space-y-1">
                  <div className="font-extrabold">
                    {REPORT_REASON_LABELS[selectedReport.reason] || selectedReport.reason}
                  </div>
                  <p>{selectedReport.details || 'Không có mô tả bổ sung.'}</p>
                </div>

                {selectedReport.post?.card_ocr_results?.length > 0 && (
                  <div className="p-3.5 rounded-2xl bg-[#f0fdfa] border border-[#99f6e4] text-xs space-y-1">
                    <div className="font-extrabold text-[#0f766e] flex items-center gap-1.5">
                      <CreditCard size={14} /> Vùng tự động phát hiện thẻ (đã che PII):
                    </div>
                    {selectedReport.post.card_ocr_results.map((ocr) => (
                      <div key={ocr.id} className="text-[#0d1c2e]">
                        {CARD_TYPE_LABELS[ocr.card_type] || ocr.card_type} —{' '}
                        <strong>{ocr.card_number_masked || ocr.holder_name || 'Có chữ OCR'}</strong>
                      </div>
                    ))}
                  </div>
                )}

                {(selectedReport.post?.raw_image_urls?.length > 0 ||
                  selectedReport.post?.image_urls?.length > 0) && (
                  <div className="grid grid-cols-3 gap-2">
                    {(selectedReport.post.raw_image_urls?.length > 0
                      ? selectedReport.post.raw_image_urls
                      : selectedReport.post.image_urls
                    )
                      .slice(0, 3)
                      .map((url) => (
                        <div
                          key={url}
                          className="aspect-square rounded-xl overflow-hidden border border-slate-200"
                        >
                          <SafeImage
                            src={url}
                            alt="Ảnh kiểm duyệt"
                            className="w-full h-full object-cover"
                            fallbackText=""
                          />
                        </div>
                      ))}
                  </div>
                )}

                {selectedReport.status === 'pending' ? (
                  <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-100">
                    <button
                      type="button"
                      disabled={actionBusy}
                      onClick={() => handleReviewReport(selectedReport.id, 'hide_post')}
                      className="flex-1 py-2.5 rounded-xl bg-[#dc2626] hover:bg-[#b91c1c] disabled:opacity-50 text-white text-xs font-bold inline-flex items-center justify-center gap-1.5 cursor-pointer"
                    >
                      <EyeOff size={14} /> Ẩn bài ngay
                    </button>
                    <button
                      type="button"
                      disabled={actionBusy}
                      onClick={() => handleReviewReport(selectedReport.id, 'dismiss')}
                      className="flex-1 py-2.5 rounded-xl bg-[#f0fdfa] border border-[#99f6e4] disabled:opacity-50 text-[#0f766e] text-xs font-bold inline-flex items-center justify-center gap-1.5 cursor-pointer"
                    >
                      <CheckCircle2 size={14} /> Đánh dấu an toàn
                    </button>
                  </div>
                ) : (
                  <div className="pt-2 border-t border-slate-100 text-xs font-bold text-[#64748b] flex items-center gap-1.5">
                    <CheckCircle2 size={14} className="text-[#0f766e]" />
                    Báo cáo này đã được xử lý (
                    {selectedReport.status === 'resolved_hidden' ? 'Đã ẩn bài' : 'Đã bỏ qua'}).
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      ) : (
        /* Posts Management Table */
        <div className="bg-white rounded-3xl border border-slate-200 overflow-x-auto">
          {posts.length === 0 ? (
            <div className="p-10 text-center text-sm text-[#64748b]">
              Không có bài đăng nào trong mục này.
            </div>
          ) : (
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[#64748b] uppercase text-[11px]">
                  <th className="p-3.5 w-10">
                    <input
                      type="checkbox"
                      aria-label="Chọn tất cả bài đăng trong trang"
                      checked={allCurrentSelected}
                      onChange={toggleSelectAllPosts}
                    />
                  </th>
                  <th className="p-3.5">Bài đăng</th>
                  <th className="p-3.5">Loại</th>
                  <th className="p-3.5">Danh mục</th>
                  <th className="p-3.5">Trạng thái</th>
                  <th className="p-3.5 text-right">Thao tác</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {posts.map((p) => (
                  <tr key={p.id} className="hover:bg-slate-50">
                    <td className="p-3.5">
                      <input
                        type="checkbox"
                        aria-label={`Chọn bài ${p.title}`}
                        checked={selectedPostIds.includes(p.id)}
                        onChange={() => toggleSelectPost(p.id)}
                      />
                    </td>
                    <td className="p-3.5">
                      <Link
                        to={`/posts/${p.id}`}
                        className="font-bold text-[#0d1c2e] hover:text-[#0f766e] line-clamp-1"
                      >
                        {p.title}
                      </Link>
                      <div className="text-[11px] text-[#64748b]">
                        {formatShortCode(p.id)} • {p.location_name || 'Chưa có địa điểm'}
                      </div>
                    </td>
                    <td className="p-3.5">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-extrabold uppercase text-white ${
                          p.post_type === 'lost' ? 'bg-[#dc2626]' : 'bg-[#0f766e]'
                        }`}
                      >
                        {p.post_type === 'lost' ? 'Báo mất' : 'Nhặt được'}
                      </span>
                    </td>
                    <td className="p-3.5 text-[#3e4947]">
                      {p.category?.name_vi || p.category?.name || 'Khác'}
                    </td>
                    <td className="p-3.5 font-semibold text-[#475569]">
                      {POST_STATUS_LABELS[p.status]}
                    </td>
                    <td className="p-3.5 text-right">
                      <button
                        type="button"
                        disabled={actionBusy}
                        onClick={() => handleDeletePost(p.id)}
                        className="p-1.5 rounded-lg text-[#64748b] hover:text-[#dc2626] hover:bg-red-50 disabled:opacity-50 cursor-pointer"
                        title="Xóa bài"
                      >
                        <Trash2 size={15} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {totalPages > 1 && (
        <div className="flex items-center justify-between pt-1">
          <span className="text-xs text-[#64748b]">
            Trang {page + 1} / {totalPages} ({activeTotal} mục)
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
              disabled={page + 1 >= totalPages || loading}
              onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl border border-slate-200 bg-white text-xs font-bold text-[#3e4947] disabled:opacity-40 cursor-pointer"
            >
              Sau <ChevronRight size={14} />
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

export default AdminPostsReportsPage;
