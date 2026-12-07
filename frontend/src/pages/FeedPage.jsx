import React, { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  Compass,
  HandHeart,
  Loader2,
  RefreshCw,
  Search,
  SearchAlert,
  ShieldCheck,
} from 'lucide-react';
import { extractApiErrorMessage, getCategories, listPosts } from '../api/client';
import PostCard from '../components/PostCard';

const PAGE_SIZE = 16;
const VALID_TYPES = new Set(['all', 'lost', 'found']);
const VALID_STATUSES = new Set(['active', 'resolved']);

const FeedPage = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [categories, setCategories] = useState([]);
  const [posts, setPosts] = useState([]);
  const [total, setTotal] = useState(0);
  const [loadedKey, setLoadedKey] = useState('');
  const [loadError, setLoadError] = useState('');
  const [reloadTick, setReloadTick] = useState(0);

  const rawType = searchParams.get('type') || 'all';
  const postType = VALID_TYPES.has(rawType) ? rawType : 'all';
  const categoryId = searchParams.get('category') || '';
  const rawStatus = searchParams.get('status') || 'active';
  const statusFilter = VALID_STATUSES.has(rawStatus) ? rawStatus : 'active';
  const urlQuery = searchParams.get('q') || '';
  const rawPage = Number.parseInt(searchParams.get('page') || '0', 10);
  const page = Number.isFinite(rawPage) && rawPage > 0 ? rawPage : 0;

  const [searchDraft, setSearchDraft] = useState({ baseUrlQuery: urlQuery, value: urlQuery });
  const searchInput = searchDraft.baseUrlQuery === urlQuery ? searchDraft.value : urlQuery;
  const setSearchInput = (nextValue) =>
    setSearchDraft({ baseUrlQuery: urlQuery, value: nextValue });

  const updateUrlParams = (patch) => {
    const next = new URLSearchParams(searchParams);
    Object.entries(patch).forEach(([k, v]) => {
      if (v === undefined || v === null || v === '' || (k === 'type' && v === 'all') || (k === 'status' && v === 'active') || (k === 'page' && Number(v) === 0)) {
        next.delete(k);
      } else {
        next.set(k, String(v));
      }
    });
    setSearchParams(next, { replace: true });
  };

  useEffect(() => {
    const trimmed = searchInput.trim();
    if (trimmed === urlQuery) return undefined;
    const timer = window.setTimeout(() => {
      const next = new URLSearchParams(searchParams);
      if (trimmed) next.set('q', trimmed);
      else next.delete('q');
      next.delete('page');
      setSearchDraft({ baseUrlQuery: trimmed, value: trimmed });
      setSearchParams(next, { replace: true });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchInput, urlQuery, searchParams, setSearchParams]);

  useEffect(() => {
    getCategories()
      .then((data) => setCategories(Array.isArray(data) ? data : []))
      .catch(() => setCategories([]));
  }, []);

  const requestKey = `${postType}|${categoryId}|${statusFilter}|${urlQuery}|${page}|${reloadTick}`;

  useEffect(() => {
    let cancelled = false;
    const params = {
      status: statusFilter,
      skip: page * PAGE_SIZE,
      limit: PAGE_SIZE,
    };
    if (postType !== 'all') params.post_type = postType;
    if (categoryId) params.category_id = categoryId;
    if (urlQuery) params.search = urlQuery;

    listPosts(params)
      .then((data) => {
        if (cancelled) return;
        setPosts(data.items || []);
        setTotal(data.total || 0);
        setLoadError('');
        setLoadedKey(requestKey);
      })
      .catch((err) => {
        if (cancelled) return;
        setPosts([]);
        setTotal(0);
        setLoadError(extractApiErrorMessage(err, 'Không thể tải danh sách bài đăng.'));
        setLoadedKey(requestKey);
      });

    return () => {
      cancelled = true;
    };
  }, [postType, categoryId, statusFilter, urlQuery, page, requestKey]);

  const loading = loadedKey !== requestKey;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 py-6 space-y-6">
      {/* Compact Hero Banner */}
      <section className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-[#0d1c2e] via-[#0f3d3e] to-[#0f766e] text-white p-6 sm:p-8 shadow-lg shadow-slate-200/70">
        <div className="relative z-10 flex flex-col lg:flex-row lg:items-center justify-between gap-6">
          <div className="max-w-2xl space-y-3">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-white/15 backdrop-blur-xs text-teal-100 text-xs font-bold">
              <ShieldCheck size={14} /> Nền tảng gắn kết công dân Việt Nam
            </span>
            <h1 className="text-2xl sm:text-4xl font-extrabold leading-tight tracking-tight">
              Tìm lại đồ thất lạc nhanh hơn bằng hình ảnh &amp; lộ trình
            </h1>
            <p className="text-sm sm:text-[15px] text-teal-50/90 leading-relaxed max-w-xl">
              Đăng ảnh món đồ và khoanh vùng quãng đường đã đi qua để AI tự động đối chiếu hình ảnh,
              OCR thẻ giấy tờ và kết nối hai chiều an toàn giữa người mất và người nhặt.
            </p>
          </div>

          <div className="flex flex-col items-start lg:items-end gap-3 shrink-0">
            <div className="flex flex-wrap items-center gap-3">
              <Link
                to="/posts/new?type=lost"
                className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-[#dc2626] hover:bg-[#b91c1c] text-white text-sm font-bold shadow-md transition-colors"
              >
                <SearchAlert size={17} /> Tôi bị mất đồ
              </Link>
              <Link
                to="/posts/new?type=found"
                className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-white hover:bg-teal-50 text-[#0f766e] text-sm font-bold shadow-md transition-colors"
              >
                <HandHeart size={17} /> Tôi nhặt được đồ
              </Link>
            </div>
            <div className="flex items-center gap-4 text-xs text-teal-100/90 font-medium">
              <span className="inline-flex items-center gap-1">
                <CheckCircle2 size={14} className="text-emerald-300" /> AI đối chiếu đa tín hiệu
              </span>
              <span>•</span>
              <span>
                {categories.length > 0
                  ? `${categories.length} danh mục phổ biến`
                  : 'Nhiều danh mục phổ biến'}
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* Filter & Search Bar */}
      <section className="bg-white rounded-2xl border border-slate-200/90 p-4 space-y-4 shadow-xs">
        <div className="flex flex-col lg:flex-row gap-3 items-stretch lg:items-center justify-between">
          <div className="inline-flex p-1 bg-slate-100 rounded-xl shrink-0">
            {[
              { id: 'all', label: 'Tất cả' },
              { id: 'lost', label: 'Báo mất' },
              { id: 'found', label: 'Nhặt được' },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => updateUrlParams({ type: tab.id, page: 0 })}
                className={`px-4 py-2 rounded-lg text-xs sm:text-sm font-bold transition-all cursor-pointer ${
                  postType === tab.id
                    ? tab.id === 'lost'
                      ? 'bg-[#dc2626] text-white shadow-xs'
                      : 'bg-[#0f766e] text-white shadow-xs'
                    : 'text-[#475569] hover:text-[#0d1c2e]'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <div className="relative flex-1">
            <Search
              size={17}
              className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64748b]"
            />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Tìm ví da, tai nghe, thẻ sinh viên hoặc địa điểm..."
              className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-[#0f766e]/20 focus:border-[#0f766e]"
            />
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <select
              value={statusFilter}
              onChange={(e) => updateUrlParams({ status: e.target.value, page: 0 })}
              className="px-3 py-2.5 rounded-xl border border-slate-200 text-sm font-semibold text-[#3e4947] bg-white focus:outline-none focus:border-[#0f766e]"
            >
              <option value="active">Đang tìm kiếm</option>
              <option value="resolved">Đã trả đồ</option>
            </select>

            <Link
              to="/map"
              className="inline-flex items-center gap-1.5 px-3.5 py-2.5 rounded-xl bg-[#eff4ff] text-[#0d1c2e] hover:bg-[#e6eeff] text-sm font-bold transition-colors"
            >
              <Compass size={16} className="text-[#0f766e]" /> Xem bản đồ
            </Link>
          </div>
        </div>

        {/* Category Pills */}
        <div className="flex items-center gap-2 overflow-x-auto pb-1">
          <button
            type="button"
            onClick={() => updateUrlParams({ category: '', page: 0 })}
            className={`px-3.5 py-1.5 rounded-full text-xs font-bold whitespace-nowrap border transition-colors cursor-pointer ${
              categoryId === ''
                ? 'bg-[#0d1c2e] text-white border-[#0d1c2e]'
                : 'bg-white text-[#475569] border-slate-200 hover:border-[#0f766e] hover:text-[#0f766e]'
            }`}
          >
            Tất cả danh mục
          </button>
          {categories.map((cat) => (
            <button
              key={cat.id}
              type="button"
              onClick={() => updateUrlParams({ category: cat.id, page: 0 })}
              className={`px-3.5 py-1.5 rounded-full text-xs font-semibold whitespace-nowrap border transition-colors cursor-pointer ${
                categoryId === cat.id
                  ? 'bg-[#0f766e] text-white border-[#0f766e]'
                  : 'bg-white text-[#475569] border-slate-200 hover:border-[#0f766e] hover:text-[#0f766e]'
              }`}
            >
              {cat.name_vi || cat.name}
            </button>
          ))}
        </div>
      </section>

      {/* Feed Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <h2 className="text-lg font-extrabold text-[#0d1c2e]">Tin đăng mới cập nhật</h2>
          {!loadError && (
            <span className="px-2.5 py-0.5 rounded-full bg-[#f0fdfa] border border-[#ccfbf1] text-xs font-bold text-[#0f766e]">
              {total} tin
            </span>
          )}
        </div>
        <span className="text-xs font-medium text-[#64748b]">Sắp xếp: Mới nhất</span>
      </div>

      {/* Posts Grid / Error / Empty */}
      {loading ? (
        <div className="py-20 flex flex-col items-center justify-center text-[#64748b] gap-3">
          <Loader2 size={28} className="animate-spin text-[#0f766e]" />
          <p className="text-sm font-medium">Đang tải bảng tin...</p>
        </div>
      ) : loadError ? (
        <div className="bg-white rounded-3xl border border-red-200 p-12 text-center space-y-3">
          <AlertTriangle size={28} className="text-[#dc2626] mx-auto" />
          <p className="text-base font-bold text-[#0d1c2e]">Không thể tải bảng tin</p>
          <p className="text-sm text-[#64748b]">{loadError}</p>
          <button
            type="button"
            onClick={() => setReloadTick((t) => t + 1)}
            className="inline-flex items-center gap-1.5 mt-2 px-5 py-2.5 rounded-xl bg-[#0f766e] hover:bg-[#005c55] text-white text-sm font-bold cursor-pointer"
          >
            <RefreshCw size={15} /> Thử lại
          </button>
        </div>
      ) : posts.length === 0 ? (
        <div className="bg-white rounded-3xl border border-slate-200 p-12 text-center space-y-3">
          <p className="text-base font-bold text-[#0d1c2e]">Không tìm thấy bài đăng phù hợp</p>
          <p className="text-sm text-[#64748b]">
            Thử đổi bộ lọc danh mục, từ khóa tìm kiếm hoặc đăng tin mới để AI tự động tìm giúp bạn.
          </p>
          <Link
            to="/posts/new"
            className="inline-flex items-center gap-1.5 mt-2 px-5 py-2.5 rounded-xl bg-[#0f766e] text-white text-sm font-bold"
          >
            + Đăng tin ngay
          </Link>
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
            {posts.map((post) => (
              <PostCard key={post.id} post={post} />
            ))}
          </div>

          {totalPages > 1 && (
            <div className="flex items-center justify-center gap-3 pt-4">
              <button
                type="button"
                disabled={page === 0}
                onClick={() => updateUrlParams({ page: Math.max(0, page - 1) })}
                className="px-4 py-2 rounded-xl border border-slate-200 bg-white text-sm font-semibold text-[#3e4947] disabled:opacity-40 hover:border-[#0f766e] cursor-pointer"
              >
                Trước
              </button>
              <span className="text-sm font-bold text-[#0d1c2e]">
                Trang {page + 1} / {totalPages}
              </span>
              <button
                type="button"
                disabled={page + 1 >= totalPages}
                onClick={() => updateUrlParams({ page: Math.min(totalPages - 1, page + 1) })}
                className="px-4 py-2 rounded-xl border border-slate-200 bg-white text-sm font-semibold text-[#3e4947] disabled:opacity-40 hover:border-[#0f766e] cursor-pointer"
              >
                Sau
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
};

export default FeedPage;
