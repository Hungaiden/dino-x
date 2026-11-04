import React, { useState, useEffect, useMemo, useCallback } from 'react';
import {
  Sparkles,
  RefreshCw,
  Search,
  Tag,
  MapPin,
  Calendar,
  Maximize2,
  X,
  CheckCircle2,
  AlertCircle,
  AlertTriangle,
  Star,
  Zap,
  Cpu,
  GitCompare,
  Check,
  XCircle,
  BarChart3,
  Layers,
  Image as ImageIcon,
  SlidersHorizontal,
  Award,
  Microscope,
  ListChecks,
  Eye,
  EyeOff,
  FolderKanban,
  Clock,
} from 'lucide-react';
import {
  getDetectionFeed,
  getDetectionStats,
  triggerBackfill,
  triggerPostDetection,
  getCategories,
  getEmbeddingStats,
  triggerEmbeddingBackfill,
  triggerSingleEmbedding,
  getMatchingStats,
  triggerPostMatching,
  triggerMatchingBackfill,
  getPostMatches,
  updateMatchStatus,
  evaluateGroundTruths,
} from '../api';

const formatPercent = (val, decimals = 1) => {
  if (val === null || val === undefined) return 'N/A';
  return `${(Number(val) * 100).toFixed(decimals)}%`;
};

const formatScoreRaw = (val) => {
  if (val === null || val === undefined) return 'None';
  return Number(val).toFixed(4);
};

const DetectionGallery = () => {
  const [feed, setFeed] = useState([]);
  const [stats, setStats] = useState(null);
  const [embeddingStats, setEmbeddingStats] = useState(null);
  const [matchingStats, setMatchingStats] = useState(null);
  const [categories, setCategories] = useState([]);
  const [loading, setLoading] = useState(true);

  // Filters
  const [postTypeFilter, setPostTypeFilter] = useState('all'); // 'all' | 'lost' | 'found'
  const [statusFilter, setStatusFilter] = useState('all');
  const [selectedCategory, setSelectedCategory] = useState('');
  const [search, setSearch] = useState('');

  // Actions state
  const [backfilling, setBackfilling] = useState(false);
  const [embeddingBackfilling, setEmbeddingBackfilling] = useState(false);
  const [matchingBackfilling, setMatchingBackfilling] = useState(false);
  const [reprocessingPostId, setReprocessingPostId] = useState(null);
  const [matchingPostId, setMatchingPostId] = useState(null);
  const [postMatchesMap, setPostMatchesMap] = useState({});
  const [openMatchesPostId, setOpenMatchesPostId] = useState(null);
  const [expandedVisualsPostId, setExpandedVisualsPostId] = useState(null);
  const [previewImage, setPreviewImage] = useState(null);
  const [message, setMessage] = useState(null);
  const [evalData, setEvalData] = useState(null);
  const [evaluating, setEvaluating] = useState(false);
  const [showEvalPanel, setShowEvalPanel] = useState(false);
  const [evalDirection, setEvalDirection] = useState('lost_to_found');

  const showNotification = (text, type = 'success') => {
    setMessage({ text, type });
    setTimeout(() => setMessage(null), 4000);
  };

  const handleRunEvaluation = async () => {
    try {
      setEvaluating(true);
      const data = await evaluateGroundTruths();
      setEvalData(data);
      setShowEvalPanel(true);
      showNotification(
        `Đã đánh giá xong ${data.summary?.ready_pairs || 0}/${data.summary?.total_ground_truths || 0} cặp Ground Truth!`,
        'success'
      );
    } catch (err) {
      showNotification(`Lỗi chạy đánh giá Ground Truths: ${err.response?.data?.detail || err.message}`, 'error');
    } finally {
      setEvaluating(false);
    }
  };

  const fetchAllData = useCallback(async (overrideSearch) => {
    const searchQuery = overrideSearch !== undefined ? overrideSearch : search;
    const [feedData, statsData, catData, embData, matchData] = await Promise.all([
      getDetectionFeed({
        status_filter: statusFilter,
        category_id: selectedCategory || undefined,
        search: searchQuery.trim() || undefined,
        limit: 30,
      }),
      getDetectionStats(),
      getCategories(),
      getEmbeddingStats().catch(() => null),
      getMatchingStats().catch(() => null),
    ]);
    return { feedData, statsData, catData, embData, matchData };
  }, [statusFilter, selectedCategory, search]);

  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      const { feedData, statsData, catData, embData, matchData } = await fetchAllData();
      setFeed(feedData);
      setStats(statsData);
      setCategories(catData);
      if (embData) setEmbeddingStats(embData);
      if (matchData) setMatchingStats(matchData);
    } catch (err) {
      console.error(err);
      showNotification(`Lỗi tải dữ liệu: ${err.message}`, 'error');
    } finally {
      setLoading(false);
    }
  }, [fetchAllData]);

  useEffect(() => {
    let active = true;
    fetchAllData()
      .then(({ feedData, statsData, catData, embData, matchData }) => {
        if (!active) return;
        setFeed(feedData);
        setStats(statsData);
        setCategories(catData);
        if (embData) setEmbeddingStats(embData);
        if (matchData) setMatchingStats(matchData);
      })
      .catch((err) => {
        if (!active) return;
        console.error(err);
        showNotification(`Lỗi tải dữ liệu: ${err.message}`, 'error');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [fetchAllData]);

  // Filter feed client-side by post_type while keeping backend filters intact
  const filteredFeed = useMemo(() => {
    if (postTypeFilter === 'all') return feed;
    return feed.filter((post) => post.post_type === postTypeFilter);
  }, [feed, postTypeFilter]);

  const countsByType = useMemo(() => {
    const lost = feed.filter((p) => p.post_type === 'lost').length;
    const found = feed.filter((p) => p.post_type === 'found').length;
    return { all: feed.length, lost, found };
  }, [feed]);

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    loadData();
  };

  const handleRunBackfill = async (limit = 5) => {
    try {
      setBackfilling(true);
      const res = await triggerBackfill(limit, false);
      showNotification(`Đã xử lý ${res.successful}/${res.processed} ảnh qua DINO-X!`, 'success');
      loadData();
    } catch (err) {
      showNotification(`Lỗi chạy Backfill DINO-X: ${err.response?.data?.detail || err.message}`, 'error');
    } finally {
      setBackfilling(false);
    }
  };

  const handleRunEmbeddingBackfill = async (limit = 200) => {
    try {
      setEmbeddingBackfilling(true);
      const res = await triggerEmbeddingBackfill(limit, false);
      showNotification(
        `CLIP: Đã sinh vector cho ${res.embedded} vật thể (Bỏ qua: ${res.skipped}, Lỗi: ${res.failed})!`,
        'success'
      );
      loadData();
    } catch (err) {
      showNotification(`Lỗi chạy Backfill Embedding: ${err.response?.data?.detail || err.message}`, 'error');
    } finally {
      setEmbeddingBackfilling(false);
    }
  };

  const handleRunMatchingBackfill = async () => {
    try {
      setMatchingBackfilling(true);
      const res = await triggerMatchingBackfill(200, 10, 0.45);
      showNotification(
        `Matching v2: Đã quét ${res.posts_processed} bài đăng (Tạo mới: ${res.matches_created}, Cập nhật: ${res.matches_updated})!`,
        'success'
      );
      loadData();
    } catch (err) {
      showNotification(`Lỗi chạy Backfill Matching: ${err.response?.data?.detail || err.message}`, 'error');
    } finally {
      setMatchingBackfilling(false);
    }
  };

  const handleSingleEmbedding = async (objectId) => {
    try {
      await triggerSingleEmbedding(objectId, true);
      showNotification('Đã sinh vector CLIP 512D cho vật thể thành công!', 'success');
      loadData();
    } catch (err) {
      showNotification(`Lỗi sinh vector: ${err.response?.data?.detail || err.message}`, 'error');
    }
  };

  const handleReprocessPost = async (postId) => {
    try {
      setReprocessingPostId(postId);
      await triggerPostDetection(postId, true);
      showNotification('Đã phân tích lại bài đăng bằng DINO-X thành công!', 'success');
      loadData();
    } catch (err) {
      showNotification(`Lỗi phân tích: ${err.response?.data?.detail || err.message}`, 'error');
    } finally {
      setReprocessingPostId(null);
    }
  };

  const handleFindMatchesForPost = async (postId) => {
    try {
      setMatchingPostId(postId);
      await triggerPostMatching(postId, 10, 0.45);
      const matchData = await getPostMatches(postId, 0.45, 10);
      const list = matchData.items || matchData.matches || [];
      setPostMatchesMap((prev) => ({ ...prev, [postId]: list }));
      setOpenMatchesPostId(postId);
      const refreshedStats = await getMatchingStats().catch(() => null);
      if (refreshedStats) setMatchingStats(refreshedStats);
    } catch (err) {
      showNotification(`Lỗi tìm gợi ý khớp: ${err.response?.data?.detail || err.message}`, 'error');
    } finally {
      setMatchingPostId(null);
    }
  };

  const handleUpdateMatchStatus = async (postId, matchId, newStatus) => {
    try {
      await updateMatchStatus(matchId, newStatus);
      const matchData = await getPostMatches(postId, 0.45, 10);
      const list = matchData.items || matchData.matches || [];
      setPostMatchesMap((prev) => ({ ...prev, [postId]: list }));
      const refreshedStats = await getMatchingStats().catch(() => null);
      if (refreshedStats) setMatchingStats(refreshedStats);
      showNotification(
        newStatus === 'confirmed' ? 'Đã xác nhận bài viết khớp!' : 'Đã từ chối gợi ý ghép cặp.',
        'success'
      );
    } catch (err) {
      showNotification(`Lỗi cập nhật trạng thái: ${err.response?.data?.detail || err.message}`, 'error');
    }
  };

  return (
    <div className="space-y-6 pb-20">
      {/* Toast Notification */}
      {message && (
        <div
          role="status"
          aria-atomic="true"
          className={`fixed top-5 right-5 z-50 px-5 py-3.5 rounded-2xl shadow-xl flex items-center gap-2.5 text-sm font-bold transition-all ${
            message.type === 'success'
              ? 'bg-emerald-600 text-white shadow-emerald-900/20'
              : 'bg-rose-600 text-white shadow-rose-900/20'
          }`}
        >
          {message.type === 'success' ? (
            <CheckCircle2 size={18} aria-hidden="true" />
          ) : (
            <AlertCircle size={18} aria-hidden="true" />
          )}
          <span>{message.text}</span>
        </div>
      )}

      {/* Bento KPI Telemetry Grid */}
      {stats && (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
          <div className="bg-white p-4 rounded-2xl border border-slate-200/80 shadow-xs flex flex-col justify-between">
            <div className="flex items-center justify-between text-slate-500">
              <span className="text-[11px] font-bold uppercase tracking-wider">Tổng số ảnh</span>
              <ImageIcon size={15} className="text-slate-400" aria-hidden="true" />
            </div>
            <p className="font-display text-2xl font-extrabold text-slate-900 mt-2">{stats.total_images}</p>
            <div className="flex items-center gap-1 text-xs text-emerald-600 font-semibold mt-1">
              <CheckCircle2 size={12} aria-hidden="true" />
              <span>Đã quét AI: {stats.completed}</span>
            </div>
          </div>

          <div className="bg-white p-4 rounded-2xl border border-slate-200/80 shadow-xs flex flex-col justify-between">
            <div className="flex items-center justify-between text-slate-500">
              <span className="text-[11px] font-bold uppercase tracking-wider">Chờ DINO-X</span>
              <Clock size={15} className="text-amber-500" aria-hidden="true" />
            </div>
            <p className="font-display text-2xl font-extrabold text-amber-600 mt-2">{stats.pending}</p>
            <p className="text-[11px] text-slate-500 font-medium mt-1">Ảnh chờ xử lý nền</p>
          </div>

          <div className="bg-white p-4 rounded-2xl border border-indigo-100 shadow-xs flex flex-col justify-between">
            <div className="flex items-center justify-between text-indigo-700">
              <span className="text-[11px] font-bold uppercase tracking-wider">Vật thể đã Crop</span>
              <Layers size={15} className="text-indigo-500" aria-hidden="true" />
            </div>
            <p className="font-display text-2xl font-extrabold text-indigo-600 mt-2">
              {stats.total_detected_objects}
            </p>
            <p className="text-[11px] text-indigo-600/80 font-medium mt-1">Tách bởi DINO-X Vision</p>
          </div>

          <div className="bg-gradient-to-br from-violet-50/60 to-white p-4 rounded-2xl border border-violet-200/70 shadow-xs flex flex-col justify-between">
            <div className="flex items-center justify-between text-violet-700">
              <span className="text-[11px] font-bold uppercase tracking-wider">Vector CLIP</span>
              <Sparkles size={15} className="text-violet-600" aria-hidden="true" />
            </div>
            <p className="font-display text-2xl font-extrabold text-violet-700 mt-2">
              {embeddingStats ? embeddingStats.embedded_objects : '...'}
            </p>
            <p className="text-[11px] text-violet-600 font-medium mt-1">Chuẩn hóa 512D L2</p>
          </div>

          <div
            className={`p-4 rounded-2xl border shadow-xs flex flex-col justify-between transition-all ${
              embeddingStats && embeddingStats.missing_embeddings > 0
                ? 'bg-amber-50/70 border-amber-200'
                : 'bg-white border-slate-200/80'
            }`}
          >
            <div className="flex items-center justify-between text-amber-800">
              <span className="text-[11px] font-bold uppercase tracking-wider">Chờ Embed</span>
              <Cpu size={15} className="text-amber-600" aria-hidden="true" />
            </div>
            <p
              className={`font-display text-2xl font-extrabold mt-2 ${
                embeddingStats && embeddingStats.missing_embeddings > 0 ? 'text-amber-700' : 'text-slate-400'
              }`}
            >
              {embeddingStats ? embeddingStats.missing_embeddings : '...'}
            </p>
            <p className="text-[11px] text-amber-700/80 font-medium mt-1">
              {embeddingStats && embeddingStats.missing_embeddings > 0
                ? 'Cần chạy Backfill CLIP'
                : 'Đồng bộ 100%'}
            </p>
          </div>

          <div className="bg-gradient-to-br from-emerald-50/60 to-white p-4 rounded-2xl border border-emerald-200/80 shadow-xs flex flex-col justify-between">
            <div className="flex items-center justify-between text-emerald-700">
              <span className="text-[11px] font-bold uppercase tracking-wider">Cặp Bài Khớp</span>
              <GitCompare size={15} className="text-emerald-600" aria-hidden="true" />
            </div>
            <p className="font-display text-2xl font-extrabold text-emerald-700 mt-2">
              {matchingStats ? matchingStats.total_matches : '...'}
            </p>
            <p className="text-[11px] text-emerald-700 font-semibold mt-1">
              Đã xác nhận: {matchingStats ? matchingStats.confirmed : 0}
            </p>
          </div>
        </div>
      )}

      {/* Control Center: Semantic Post-Type Tabs + Search & AI Pipeline Actions */}
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs overflow-hidden">
        {/* Top Row: Clear Semantic Lost vs Found Switcher + AI Operations */}
        <div className="p-4 sm:px-6 border-b border-slate-100 bg-slate-50/60 flex flex-col xl:flex-row xl:items-center justify-between gap-4">
          {/* Semantic Post Type Filter Pills */}
          <div className="flex flex-wrap items-center gap-2" role="tablist" aria-label="Lọc theo loại tin">
            <button
              type="button"
              role="tab"
              aria-selected={postTypeFilter === 'all'}
              onClick={() => setPostTypeFilter('all')}
              className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs sm:text-sm font-bold transition-all cursor-pointer ${
                postTypeFilter === 'all'
                  ? 'bg-slate-900 text-white shadow-xs'
                  : 'bg-white text-slate-600 hover:bg-slate-100 border border-slate-200/80'
              }`}
            >
              <span>Tất cả tin đăng</span>
              <span
                className={`px-2 py-0.5 rounded-full text-[11px] font-extrabold ${
                  postTypeFilter === 'all' ? 'bg-white/20 text-white' : 'bg-slate-100 text-slate-700'
                }`}
              >
                {countsByType.all}
              </span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={postTypeFilter === 'lost'}
              onClick={() => setPostTypeFilter('lost')}
              className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs sm:text-sm font-bold transition-all cursor-pointer ${
                postTypeFilter === 'lost'
                  ? 'bg-rose-600 text-white shadow-sm shadow-rose-500/20'
                  : 'bg-rose-50/70 text-rose-700 hover:bg-rose-100/80 border border-rose-200'
              }`}
            >
              <AlertTriangle size={15} aria-hidden="true" />
              <span>Đồ Bị Mất (Lost)</span>
              <span
                className={`px-2 py-0.5 rounded-full text-[11px] font-extrabold ${
                  postTypeFilter === 'lost' ? 'bg-white/20 text-white' : 'bg-rose-100 text-rose-800'
                }`}
              >
                {countsByType.lost}
              </span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={postTypeFilter === 'found'}
              onClick={() => setPostTypeFilter('found')}
              className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs sm:text-sm font-bold transition-all cursor-pointer ${
                postTypeFilter === 'found'
                  ? 'bg-emerald-600 text-white shadow-sm shadow-emerald-500/20'
                  : 'bg-emerald-50/70 text-emerald-700 hover:bg-emerald-100/80 border border-emerald-200'
              }`}
            >
              <CheckCircle2 size={15} aria-hidden="true" />
              <span>Đồ Nhặt Được (Found)</span>
              <span
                className={`px-2 py-0.5 rounded-full text-[11px] font-extrabold ${
                  postTypeFilter === 'found' ? 'bg-white/20 text-white' : 'bg-emerald-100 text-emerald-800'
                }`}
              >
                {countsByType.found}
              </span>
            </button>
          </div>

          {/* AI Batch Operations Toolbar */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => handleRunBackfill(5)}
              disabled={backfilling}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold rounded-xl shadow-2xs transition-all active:scale-95 disabled:opacity-50 cursor-pointer"
              title="Chạy DINO-X nhận diện cho 5 ảnh đang chờ trong DB"
            >
              <Zap size={14} className={backfilling ? 'animate-bounce' : ''} aria-hidden="true" />
              <span>{backfilling ? 'Đang chạy DINO-X...' : 'Backfill DINO-X (5)'}</span>
            </button>

            <button
              type="button"
              onClick={() => handleRunEmbeddingBackfill(200)}
              disabled={embeddingBackfilling || (embeddingStats && embeddingStats.missing_embeddings === 0)}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-violet-600 hover:bg-violet-700 text-white text-xs font-bold rounded-xl shadow-2xs transition-all active:scale-95 disabled:opacity-40 cursor-pointer"
              title="Chạy mô hình CLIP sinh vector 512D cho các vật thể chưa có embedding"
            >
              <Cpu size={14} className={embeddingBackfilling ? 'animate-spin' : ''} aria-hidden="true" />
              <span>
                {embeddingBackfilling
                  ? 'Đang Embed CLIP...'
                  : `Backfill CLIP (${embeddingStats ? embeddingStats.missing_embeddings : 0})`}
              </span>
            </button>

            <button
              type="button"
              onClick={handleRunMatchingBackfill}
              disabled={matchingBackfilling}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold rounded-xl shadow-2xs transition-all active:scale-95 disabled:opacity-50 cursor-pointer"
              title="Chạy so khớp 4-Signal cho toàn bộ bài đăng"
            >
              <GitCompare size={14} className={matchingBackfilling ? 'animate-spin' : ''} aria-hidden="true" />
              <span>{matchingBackfilling ? 'Đang Matching...' : 'Chạy Tất Cả Matching'}</span>
            </button>

            <button
              type="button"
              onClick={handleRunEvaluation}
              disabled={evaluating}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-amber-500 hover:bg-amber-600 text-white text-xs font-extrabold rounded-xl shadow-2xs transition-all active:scale-95 disabled:opacity-50 cursor-pointer"
              title="Chạy đánh giá định lượng mô hình trên bảng ground_truths"
            >
              <BarChart3 size={14} className={evaluating ? 'animate-spin' : ''} aria-hidden="true" />
              <span>{evaluating ? 'Đang chấm điểm...' : 'Đánh Giá Ground Truths'}</span>
            </button>
          </div>
        </div>

        {/* Bottom Row: Search Input & Category / AI Status Filters */}
        <div className="p-4 sm:px-6 flex flex-col md:flex-row md:items-center justify-between gap-3">
          <form onSubmit={handleSearchSubmit} className="relative flex-1">
            <Search
              size={16}
              className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
            <input
              type="text"
              placeholder="Tìm kiếm theo tên đồ vật, đặc điểm mô tả, địa điểm thất lạc..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full pl-10 pr-24 py-2.5 text-xs sm:text-sm bg-slate-50/70 border border-slate-200 rounded-xl focus:bg-white focus:outline-none focus:border-indigo-500 focus:ring-3 focus:ring-indigo-500/15 transition-all"
            />
            <button
              type="submit"
              className="absolute right-1.5 top-1/2 -translate-y-1/2 px-3 py-1.5 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold rounded-lg transition-colors cursor-pointer"
            >
              Tìm kiếm
            </button>
          </form>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative flex items-center">
              <FolderKanban
                size={14}
                className="absolute left-3 text-slate-400 pointer-events-none"
                aria-hidden="true"
              />
              <select
                aria-label="Lọc theo danh mục"
                value={selectedCategory}
                onChange={(e) => setSelectedCategory(e.target.value)}
                className="pl-8 pr-4 py-2.5 text-xs sm:text-sm border border-slate-200 rounded-xl bg-slate-50/70 hover:bg-white focus:bg-white focus:outline-none focus:border-indigo-500 font-medium text-slate-700 cursor-pointer"
              >
                <option value="">Tất cả danh mục</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name_vi || c.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="relative flex items-center">
              <SlidersHorizontal
                size={14}
                className="absolute left-3 text-slate-400 pointer-events-none"
                aria-hidden="true"
              />
              <select
                aria-label="Lọc theo trạng thái xử lý AI"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="pl-8 pr-4 py-2.5 text-xs sm:text-sm border border-slate-200 rounded-xl bg-slate-50/70 hover:bg-white focus:bg-white focus:outline-none focus:border-indigo-500 font-medium text-slate-700 cursor-pointer"
              >
                <option value="all">Tất cả trạng thái AI</option>
                <option value="detected_only">Đã phát hiện vật thể AI</option>
                <option value="pending_only">Đang chờ xử lý DINO-X</option>
                <option value="failed_only">Quét bị lỗi (Failed)</option>
              </select>
            </div>

            <button
              type="button"
              onClick={loadData}
              disabled={loading}
              aria-label="Làm mới dữ liệu"
              className="p-2.5 text-slate-600 hover:text-indigo-600 bg-slate-50 hover:bg-indigo-50 border border-slate-200 rounded-xl transition-all cursor-pointer"
              title="Làm mới danh sách"
            >
              <RefreshCw size={17} className={loading ? 'animate-spin text-indigo-600' : ''} aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>

      {/* GROUND TRUTH BENCHMARK PANEL */}
      {showEvalPanel && evalData && (() => {
        const activeMetrics =
          evalDirection === 'lost_to_found'
            ? evalData.metrics_lost_to_found
            : evalDirection === 'found_to_lost'
            ? evalData.metrics_found_to_lost
            : evalData.metrics_bidirectional;

        return (
          <div className="bg-white rounded-2xl border-2 border-amber-300 shadow-lg overflow-hidden">
            {/* Header */}
            <div className="bg-gradient-to-r from-amber-500 to-orange-600 px-6 py-4 text-white flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h3 className="text-base sm:text-lg font-extrabold uppercase tracking-wide flex items-center gap-2">
                  <Award size={20} aria-hidden="true" />
                  <span>Báo Cáo Đánh Giá Định Lượng Mô Hình Matching (Ground Truth Benchmark)</span>
                </h3>
                <p className="text-xs text-amber-100 mt-0.5">
                  Tổng cặp Ground Truth: <strong>{evalData.summary?.total_ground_truths}</strong> • Đủ vector đánh giá: <strong>{evalData.summary?.ready_pairs}</strong> • Kho ứng viên: <strong>{evalData.summary?.candidate_lost_posts_pool} Lost × {evalData.summary?.candidate_found_posts_pool} Found</strong>
                </p>
              </div>

              <div className="flex items-center gap-2">
                <select
                  aria-label="Chiều đánh giá Ground Truth"
                  value={evalDirection}
                  onChange={(e) => setEvalDirection(e.target.value)}
                  className="px-3 py-1.5 text-xs font-bold bg-white text-slate-900 rounded-xl border-0 focus:outline-none cursor-pointer"
                >
                  <option value="lost_to_found">Chiều: Bài Mất → Tìm Bài Nhặt (Lost → Found)</option>
                  <option value="found_to_lost">Chiều: Bài Nhặt → Tìm Bài Mất (Found → Lost)</option>
                  <option value="bidirectional">Trung bình cả 2 chiều (Bidirectional)</option>
                </select>
                <button
                  type="button"
                  onClick={() => setShowEvalPanel(false)}
                  className="px-3 py-1.5 bg-black/20 hover:bg-black/30 text-white text-xs font-bold rounded-xl flex items-center gap-1 cursor-pointer"
                >
                  <X size={14} aria-hidden="true" />
                  <span>Đóng</span>
                </button>
              </div>
            </div>

            <div className="p-6 space-y-6">
              {/* 1. Core Metrics */}
              {activeMetrics && (
                <div className="grid grid-cols-2 sm:grid-cols-6 gap-3">
                  <div className="bg-emerald-50 border border-emerald-200 p-3.5 rounded-xl">
                    <p className="text-[10px] font-extrabold text-emerald-800 uppercase">Top-1 Accuracy (Hit@1)</p>
                    <p className="text-2xl font-black text-emerald-700 mt-1">{formatPercent(activeMetrics.hit_at_1)}</p>
                    <p className="text-[11px] text-emerald-700 font-semibold mt-0.5">
                      Đúng #1: {activeMetrics.count_at_1}/{activeMetrics.total_queries} truy vấn
                    </p>
                  </div>

                  <div className="bg-teal-50 border border-teal-200 p-3.5 rounded-xl">
                    <p className="text-[10px] font-extrabold text-teal-800 uppercase">Top-3 Accuracy (Hit@3)</p>
                    <p className="text-2xl font-black text-teal-700 mt-1">{formatPercent(activeMetrics.hit_at_3)}</p>
                    <p className="text-[11px] text-teal-700 font-semibold mt-0.5">
                      Trong Top-3: {activeMetrics.count_at_3}/{activeMetrics.total_queries}
                    </p>
                  </div>

                  <div className="bg-indigo-50 border border-indigo-200 p-3.5 rounded-xl">
                    <p className="text-[10px] font-extrabold text-indigo-800 uppercase">Top-5 / Top-10 Accuracy</p>
                    <p className="text-xl font-black text-indigo-700 mt-1">
                      {formatPercent(activeMetrics.hit_at_5)} <span className="text-xs font-bold text-slate-400">/</span> {formatPercent(activeMetrics.hit_at_10)}
                    </p>
                    <p className="text-[11px] text-indigo-700 font-semibold mt-0.5">
                      Top-5: {activeMetrics.count_at_5} • Top-10: {activeMetrics.count_at_10}
                    </p>
                  </div>

                  <div className="bg-violet-50 border border-violet-200 p-3.5 rounded-xl">
                    <p className="text-[10px] font-extrabold text-violet-800 uppercase">MRR (Mean Reciprocal Rank)</p>
                    <p className="text-2xl font-black text-violet-700 mt-1">{formatPercent(activeMetrics.mrr)}</p>
                    <p className="text-[11px] font-mono text-violet-700 mt-0.5">
                      Raw MRR: {formatScoreRaw(activeMetrics.mrr)}
                    </p>
                  </div>

                  <div className="bg-blue-50 border border-blue-200 p-3.5 rounded-xl">
                    <p className="text-[10px] font-extrabold text-blue-800 uppercase">NDCG@5 / NDCG@10</p>
                    <p className="text-xl font-black text-blue-700 mt-1">
                      {formatPercent(activeMetrics.ndcg_at_5)} <span className="text-xs font-bold text-slate-400">/</span> {formatPercent(activeMetrics.ndcg_at_10)}
                    </p>
                    <p className="text-[11px] font-mono text-blue-700 mt-0.5">
                      NDCG@5: {formatScoreRaw(activeMetrics.ndcg_at_5)}
                    </p>
                  </div>

                  <div className="bg-amber-50 border border-amber-200 p-3.5 rounded-xl">
                    <p className="text-[10px] font-extrabold text-amber-800 uppercase">Biên Độ Phân Tách (Δ Gap)</p>
                    <p className="text-2xl font-black text-amber-700 mt-1">+{formatPercent(activeMetrics.score_gap)}</p>
                    <p className="text-[10px] text-amber-800 font-semibold mt-0.5">
                      Đúng: {formatPercent(activeMetrics.mean_positive_score)} vs Sai: {formatPercent(activeMetrics.mean_hard_negative_score)}
                    </p>
                  </div>
                </div>
              )}

              {/* 2. Ablation Study Table */}
              {evalData.ablation_study && (
                <div className="space-y-2">
                  <h4 className="text-xs sm:text-sm font-black text-slate-900 uppercase flex items-center gap-1.5">
                    <Microscope size={16} className="text-indigo-600" aria-hidden="true" />
                    <span>Bảng So Sánh Hiệu Quả Các Cấu Hình Công Thức (Ablation Study)</span>
                  </h4>
                  <div className="overflow-x-auto rounded-xl border border-slate-200">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead>
                        <tr className="bg-slate-100 text-slate-700 font-extrabold uppercase text-[11px]">
                          <th className="py-2.5 px-3 border-b">Cấu hình thử nghiệm</th>
                          <th className="py-2.5 px-3 border-b text-center">Top-1 Acc</th>
                          <th className="py-2.5 px-3 border-b text-center">Top-3 Acc</th>
                          <th className="py-2.5 px-3 border-b text-center">Top-5 Acc</th>
                          <th className="py-2.5 px-3 border-b text-center">Top-10 Acc</th>
                          <th className="py-2.5 px-3 border-b text-center">MRR</th>
                          <th className="py-2.5 px-3 border-b text-center">NDCG@5</th>
                          <th className="py-2.5 px-3 border-b text-center">Score Gap (Δ)</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {evalData.ablation_study.map((row) => {
                          const m = row[evalDirection] || row.lost_to_found;
                          const isFull = row.config_key === 'c4_full';
                          return (
                            <tr
                              key={row.config_key}
                              className={isFull ? 'bg-emerald-50/70 font-bold text-emerald-950' : 'hover:bg-slate-50'}
                            >
                              <td className="py-2.5 px-3 font-bold">
                                {row.config_name}
                                {isFull && (
                                  <span className="ml-2 px-2 py-0.5 text-[10px] bg-emerald-600 text-white rounded-full font-extrabold">
                                    Đang áp dụng
                                  </span>
                                )}
                              </td>
                              <td className="py-2.5 px-3 text-center font-extrabold text-emerald-700">
                                {formatPercent(m.hit_at_1)} ({m.count_at_1}/{m.total_queries})
                              </td>
                              <td className="py-2.5 px-3 text-center">{formatPercent(m.hit_at_3)}</td>
                              <td className="py-2.5 px-3 text-center">{formatPercent(m.hit_at_5)}</td>
                              <td className="py-2.5 px-3 text-center">{formatPercent(m.hit_at_10)}</td>
                              <td className="py-2.5 px-3 text-center font-mono font-extrabold text-violet-700">
                                {formatScoreRaw(m.mrr)}
                              </td>
                              <td className="py-2.5 px-3 text-center font-mono">{formatScoreRaw(m.ndcg_at_5)}</td>
                              <td className="py-2.5 px-3 text-center font-mono text-amber-700">
                                +{formatPercent(m.score_gap)}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* 3. Pair Details Table */}
              {evalData.pair_details && (
                <div className="space-y-2">
                  <h4 className="text-xs sm:text-sm font-black text-slate-900 uppercase flex items-center gap-1.5">
                    <ListChecks size={16} className="text-emerald-600" aria-hidden="true" />
                    <span>Chi Tiết Đánh Giá Từng Cặp Đáp Án Chuẩn ({evalData.pair_details.length} cặp)</span>
                  </h4>
                  <div className="overflow-x-auto max-h-[420px] overflow-y-auto rounded-xl border border-slate-200">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead className="sticky top-0 bg-slate-100 text-slate-700 font-extrabold uppercase text-[10px] z-10">
                        <tr>
                          <th className="py-2.5 px-3 border-b">#</th>
                          <th className="py-2.5 px-3 border-b">Bài Báo Mất (Lost Post)</th>
                          <th className="py-2.5 px-3 border-b">Bài Nhặt Được Chuẩn (Found Post)</th>
                          <th className="py-2.5 px-3 border-b text-center">Rank (L→F)</th>
                          <th className="py-2.5 px-3 border-b text-center">Rank (F→L)</th>
                          <th className="py-2.5 px-3 border-b text-center">Total</th>
                          <th className="py-2.5 px-3 border-b text-center">Image</th>
                          <th className="py-2.5 px-3 border-b text-center">Category</th>
                          <th className="py-2.5 px-3 border-b text-center">Location</th>
                          <th className="py-2.5 px-3 border-b text-center">Time</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {evalData.pair_details.map((item, idx) => {
                          const s = item.scores || {};
                          const r1 = item.rank_lost_to_found;
                          const r2 = item.rank_found_to_lost;
                          return (
                            <tr key={item.ground_truth_id} className="hover:bg-slate-50">
                              <td className="py-2.5 px-3 font-mono text-slate-400">{idx + 1}</td>
                              <td className="py-2.5 px-3">
                                <p className="font-bold text-slate-900">{item.lost_post?.title}</p>
                                <p className="text-[10px] text-slate-500">
                                  Nhóm: <strong>{item.lost_post?.canonical_group || 'N/A'}</strong> • {item.lost_post?.location_name || 'N/A'}
                                </p>
                              </td>
                              <td className="py-2.5 px-3">
                                <p className="font-bold text-slate-900">{item.found_post?.title}</p>
                                <p className="text-[10px] text-slate-500">
                                  Nhóm: <strong>{item.found_post?.canonical_group || 'N/A'}</strong> • {item.found_post?.location_name || 'N/A'}
                                </p>
                                {item.top1_competitor && r1 !== 1 && (
                                  <p className="text-[10px] text-amber-700 mt-0.5">
                                    Đứng #1 hiện tại: &quot;{item.top1_competitor.title}&quot; ({formatPercent(item.top1_competitor.score)})
                                  </p>
                                )}
                              </td>
                              <td className="py-2.5 px-3 text-center">
                                {r1 === 1 ? (
                                  <span className="px-2 py-0.5 bg-emerald-600 text-white rounded-full font-black text-[11px]">
                                    TOP #1
                                  </span>
                                ) : r1 !== null && r1 <= 5 ? (
                                  <span className="px-2 py-0.5 bg-indigo-100 text-indigo-800 rounded-full font-bold text-[11px]">
                                    TOP #{r1}
                                  </span>
                                ) : r1 !== null ? (
                                  <span className="px-2 py-0.5 bg-amber-100 text-amber-800 rounded-full font-bold text-[11px]">
                                    #{r1}
                                  </span>
                                ) : (
                                  <span className="px-2 py-0.5 bg-rose-100 text-rose-700 rounded-full font-bold text-[11px]">
                                    Miss
                                  </span>
                                )}
                              </td>
                              <td className="py-2.5 px-3 text-center">
                                {r2 === 1 ? (
                                  <span className="px-2 py-0.5 bg-emerald-600 text-white rounded-full font-black text-[11px]">
                                    TOP #1
                                  </span>
                                ) : r2 !== null ? (
                                  <span className="px-2 py-0.5 bg-slate-100 text-slate-700 rounded-full font-bold text-[11px]">
                                    #{r2}
                                  </span>
                                ) : (
                                  <span className="px-2 py-0.5 bg-rose-100 text-rose-700 rounded-full font-bold text-[11px]">
                                    Miss
                                  </span>
                                )}
                              </td>
                              <td className="py-2.5 px-3 text-center font-extrabold text-emerald-700">
                                {formatPercent(s.total_score)}
                              </td>
                              <td className="py-2.5 px-3 text-center text-indigo-600 font-bold">
                                {formatPercent(s.image_score)}
                              </td>
                              <td className="py-2.5 px-3 text-center text-violet-600 font-bold">
                                {formatPercent(s.category_score)}
                              </td>
                              <td className="py-2.5 px-3 text-center text-teal-600">
                                {s.location_score !== null && s.location_score !== undefined
                                  ? formatPercent(s.location_score)
                                  : '-'}
                              </td>
                              <td className="py-2.5 px-3 text-center text-amber-600">
                                {s.time_score !== null && s.time_score !== undefined
                                  ? formatPercent(s.time_score)
                                  : '-'}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          </div>
        );
      })()}

      {/* Commercial Post Feed */}
      {loading ? (
        <div className="p-16 text-center text-slate-500 font-medium bg-white rounded-2xl border border-slate-200/80 shadow-xs">
          <div className="w-9 h-9 border-3 border-indigo-600 border-t-transparent rounded-full animate-spin mx-auto mb-3" />
          <p className="text-sm font-bold text-slate-700">Đang đồng bộ dữ liệu bài đăng & trạng thái AI...</p>
        </div>
      ) : filteredFeed.length === 0 ? (
        <div className="p-16 text-center text-slate-500 bg-white rounded-2xl border border-dashed border-slate-300 space-y-2">
          <p className="text-base font-bold text-slate-700">Không tìm thấy bài đăng nào phù hợp</p>
          <p className="text-xs text-slate-500">Hãy thử thay đổi bộ lọc loại tin (Bị mất / Nhặt được) hoặc từ khóa tìm kiếm.</p>
        </div>
      ) : (
        <div className="space-y-4">
          {filteredFeed.map((post) => {
            const isLost = post.post_type === 'lost';
            const isReprocessing = reprocessingPostId === post.id;
            const isMatching = matchingPostId === post.id;
            const postMatches = postMatchesMap[post.id] || [];
            const isMatchesOpen = openMatchesPostId === post.id;
            const isVisualsOpen = expandedVisualsPostId === post.id;
            const images = post.images || [];
            const primaryImg = images.find((img) => img.is_primary) || images[0];
            const completedCount = images.filter((img) => img.processing_status === 'completed').length;
            const hasFailed = images.some((img) => img.processing_status === 'failed');
            const allCompleted = images.length > 0 && completedCount === images.length;
            const detectedObjects = post.detected_objects || [];
            const uniqueLabels = [...new Set(detectedObjects.map((o) => o.label).filter(Boolean))];
            const embeddedCount = detectedObjects.filter((o) => o.has_embedding).length;

            return (
              <article
                key={post.id}
                className={`bg-white rounded-2xl border border-l-4 transition-all overflow-hidden ${
                  isLost ? 'border-l-rose-500' : 'border-l-emerald-500'
                } ${
                  isMatchesOpen
                    ? 'border-emerald-400 shadow-md ring-2 ring-emerald-500/15'
                    : 'border-slate-200/80 shadow-xs hover:shadow-md hover:border-slate-300'
                }`}
              >
                {/* Main Post Card Row */}
                <div className="p-4 sm:p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
                  <div className="flex items-start gap-4 flex-1 min-w-0">
                    {/* Compact Thumbnail Preview */}
                    <div
                      onClick={() =>
                        primaryImg?.original_url
                          ? setPreviewImage(primaryImg.original_url)
                          : setExpandedVisualsPostId(isVisualsOpen ? null : post.id)
                      }
                      className="relative w-20 h-20 sm:w-24 sm:h-24 rounded-2xl overflow-hidden bg-slate-100 border border-slate-200 shrink-0 cursor-pointer group"
                      title="Nhấn để phóng to ảnh"
                    >
                      {primaryImg?.original_url ? (
                        <>
                          <img
                            src={primaryImg.original_url}
                            alt={post.title}
                            className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                          />
                          {images.length > 1 && (
                            <span className="absolute bottom-1.5 right-1.5 px-1.5 py-0.5 rounded-md bg-slate-900/80 text-white text-[10px] font-bold">
                              +{images.length - 1} ảnh
                            </span>
                          )}
                        </>
                      ) : (
                        <div className="w-full h-full flex flex-col items-center justify-center text-slate-400 text-[10px] font-medium">
                          <ImageIcon size={18} aria-hidden="true" />
                          <span>No image</span>
                        </div>
                      )}
                    </div>

                    {/* Post Metadata & AI Status */}
                    <div className="space-y-2 flex-1 min-w-0">
                      {/* Semantic Badges Row */}
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`inline-flex items-center gap-1.5 text-[11px] font-extrabold px-3 py-1 rounded-full border ${
                            isLost
                              ? 'bg-rose-50 text-rose-700 border-rose-200'
                              : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                          }`}
                        >
                          {isLost ? (
                            <>
                              <AlertTriangle size={12} className="text-rose-600" aria-hidden="true" />
                              <span>TIN BÁO MẤT ĐỒ</span>
                            </>
                          ) : (
                            <>
                              <CheckCircle2 size={12} className="text-emerald-600" aria-hidden="true" />
                              <span>TIN NHẶT ĐƯỢC ĐỒ</span>
                            </>
                          )}
                        </span>

                        <span className="text-[11px] font-bold text-slate-700 bg-slate-100 border border-slate-200/80 px-2.5 py-1 rounded-full inline-flex items-center gap-1">
                          <Tag size={11} className="text-slate-500" aria-hidden="true" />
                          <span>{post.category?.name_vi || post.category?.name || 'Khác'}</span>
                        </span>

                        {uniqueLabels.length > 0 && (
                          <span className="text-[11px] font-bold text-indigo-700 bg-indigo-50 border border-indigo-200/80 px-2.5 py-1 rounded-full inline-flex items-center gap-1">
                            <Sparkles size={11} className="text-indigo-600" aria-hidden="true" />
                            <span>DINO-X: {uniqueLabels.join(', ')}</span>
                          </span>
                        )}

                        <span
                          className={`text-[11px] font-bold px-2.5 py-1 rounded-full border inline-flex items-center gap-1 ${
                            embeddedCount > 0
                              ? 'bg-violet-50 text-violet-700 border-violet-200'
                              : 'bg-amber-50 text-amber-700 border-amber-200'
                          }`}
                        >
                          <Cpu size={11} aria-hidden="true" />
                          <span>
                            {embeddedCount > 0
                              ? `${embeddedCount}/${detectedObjects.length} vector CLIP (${images.length} ảnh)`
                              : `${images.length} ảnh (chờ vector)`}
                          </span>
                        </span>

                        <span className="text-[11px] text-slate-400 font-mono">
                          #{post.id.slice(0, 8)}
                        </span>
                      </div>

                      {/* Title & Description */}
                      <div>
                        <h4 className="text-base sm:text-lg font-extrabold text-slate-900 leading-snug">
                          {post.title}
                        </h4>
                        {post.description && (
                          <p className="text-xs sm:text-sm text-slate-600 mt-0.5 line-clamp-2">
                            {post.description}
                          </p>
                        )}
                      </div>

                      {/* Location & Event Date */}
                      <div className="flex flex-wrap items-center gap-4 text-xs text-slate-500 font-medium">
                        <span className="inline-flex items-center gap-1.5">
                          <MapPin size={13} className="text-teal-600" aria-hidden="true" />
                          <span>{post.location_name || 'Chưa cập nhật địa điểm'}</span>
                        </span>
                        <span className="inline-flex items-center gap-1.5">
                          <Calendar size={13} className="text-amber-600" aria-hidden="true" />
                          <span>
                            {post.event_time
                              ? new Date(post.event_time).toLocaleDateString('vi-VN')
                              : 'Chưa cập nhật thời gian'}
                          </span>
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Right Action Buttons */}
                  <div className="flex flex-wrap items-center gap-2 shrink-0 pt-2 lg:pt-0 border-t lg:border-t-0 border-slate-100">
                    <button
                      type="button"
                      onClick={() => handleFindMatchesForPost(post.id)}
                      disabled={isMatching}
                      className="inline-flex items-center gap-1.5 px-4 py-2.5 text-xs sm:text-sm font-extrabold text-white bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 rounded-xl shadow-xs transition-all active:scale-95 disabled:opacity-50 cursor-pointer"
                      title="So khớp bài đăng này và hiển thị Top-K bài viết tương đồng nhất"
                    >
                      <GitCompare size={15} className={isMatching ? 'animate-spin' : ''} aria-hidden="true" />
                      <span>{isMatching ? 'Đang đối sánh...' : 'Tìm Top-K Bài Khớp'}</span>
                    </button>

                    <button
                      type="button"
                      onClick={() => setExpandedVisualsPostId(isVisualsOpen ? null : post.id)}
                      className={`inline-flex items-center gap-1.5 px-3.5 py-2.5 text-xs font-bold rounded-xl border transition-all cursor-pointer ${
                        isVisualsOpen
                          ? 'bg-slate-900 text-white border-slate-900'
                          : 'bg-slate-50 hover:bg-slate-100 text-slate-700 border-slate-200'
                      }`}
                    >
                      {isVisualsOpen ? (
                        <>
                          <EyeOff size={14} aria-hidden="true" />
                          <span>Ẩn Ảnh & AI</span>
                        </>
                      ) : (
                        <>
                          <Eye size={14} aria-hidden="true" />
                          <span>Ảnh & AI ({images.length})</span>
                        </>
                      )}
                    </button>

                    <button
                      type="button"
                      onClick={() => handleReprocessPost(post.id)}
                      disabled={isReprocessing}
                      className="inline-flex items-center gap-1.5 px-3 py-2.5 text-xs font-bold text-indigo-600 hover:text-indigo-700 bg-indigo-50 hover:bg-indigo-100 rounded-xl transition-all border border-indigo-200/60 disabled:opacity-50 cursor-pointer"
                      title="Gọi lại DINO-X nhận diện lại bài đăng này"
                    >
                      <RefreshCw size={13} className={isReprocessing ? 'animate-spin' : ''} aria-hidden="true" />
                      <span>{isReprocessing ? 'Đang quét...' : 'Quét lại AI'}</span>
                    </button>
                  </div>
                </div>

                {/* EXPANDABLE AI DETECTION & FULL MULTI-IMAGE GALLERY */}
                {isVisualsOpen && (
                  <div className="p-5 bg-slate-50/80 border-t border-slate-200/80 grid grid-cols-1 md:grid-cols-12 gap-6">
                    {/* Left 5 cols: All Original Uploaded Images */}
                    <div className="md:col-span-5 space-y-3">
                      <div className="flex items-center justify-between text-xs font-extrabold text-slate-700 uppercase tracking-wider">
                        <span className="flex items-center gap-1.5">
                          <ImageIcon size={14} className="text-indigo-600" aria-hidden="true" />
                          <span>Toàn Bộ Ảnh Gốc ({images.length})</span>
                        </span>
                        <span
                          className={`text-[10px] px-2.5 py-0.5 rounded-full font-bold border ${
                            allCompleted
                              ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                              : hasFailed
                              ? 'bg-rose-50 text-rose-700 border-rose-200'
                              : 'bg-amber-50 text-amber-700 border-amber-200'
                          }`}
                        >
                          {allCompleted
                            ? `Đã quét xong (${completedCount}/${images.length})`
                            : `${completedCount}/${images.length} hoàn tất`}
                        </span>
                      </div>

                      {images.length === 0 ? (
                        <div className="aspect-video rounded-xl bg-white border border-slate-200 flex items-center justify-center text-xs text-slate-400">
                          Bài đăng chưa có ảnh gốc
                        </div>
                      ) : images.length === 1 ? (
                        <div
                          onClick={() => setPreviewImage(images[0].original_url)}
                          className="relative aspect-square max-h-72 w-full rounded-xl overflow-hidden bg-white border border-slate-200 group cursor-pointer"
                        >
                          <img
                            src={images[0].original_url}
                            alt={post.title}
                            className="w-full h-full object-cover"
                          />
                          <div className="absolute top-2 left-2 flex items-center gap-1.5">
                            <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-slate-900/75 text-white">
                              #1
                            </span>
                            {images[0].is_primary && (
                              <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-amber-500 text-white flex items-center gap-1">
                                <Star size={10} fill="currentColor" aria-hidden="true" />
                                <span>Ảnh chính</span>
                              </span>
                            )}
                          </div>
                          <button
                            type="button"
                            aria-label="Phóng to ảnh gốc"
                            onClick={(e) => {
                              e.stopPropagation();
                              setPreviewImage(images[0].original_url);
                            }}
                            className="absolute bottom-2 right-2 p-2 bg-slate-900/75 text-white rounded-lg opacity-0 group-hover:opacity-100 transition-opacity cursor-pointer"
                          >
                            <Maximize2 size={14} aria-hidden="true" />
                          </button>
                        </div>
                      ) : (
                        <div className="grid grid-cols-2 gap-2.5 max-h-80 overflow-y-auto pr-1">
                          {images.map((img, idx) => (
                            <div
                              key={img.id || idx}
                              onClick={() => setPreviewImage(img.original_url)}
                              className="relative aspect-square rounded-xl overflow-hidden bg-white border border-slate-200 group hover:border-indigo-400 transition-all cursor-pointer"
                            >
                              <img
                                src={img.original_url}
                                alt={`${post.title} - ảnh ${idx + 1}`}
                                className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                              />
                              <div className="absolute top-1.5 left-1.5 flex items-center gap-1">
                                <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-900/75 text-white">
                                  #{idx + 1}
                                </span>
                                {img.is_primary && (
                                  <span className="text-[9px] font-bold px-1.5 py-0.5 rounded bg-amber-500 text-white flex items-center gap-0.5">
                                    <Star size={9} fill="currentColor" aria-hidden="true" />
                                    <span>Chính</span>
                                  </span>
                                )}
                              </div>
                              <div className="absolute bottom-1.5 left-1.5">
                                <span
                                  className={`text-[9px] font-bold px-1.5 py-0.5 rounded ${
                                    img.processing_status === 'completed'
                                      ? 'bg-emerald-600/90 text-white'
                                      : img.processing_status === 'failed'
                                      ? 'bg-rose-600/90 text-white'
                                      : 'bg-amber-500/90 text-white'
                                  }`}
                                >
                                  {img.processing_status === 'completed'
                                    ? 'Đã quét'
                                    : img.processing_status === 'failed'
                                    ? 'Lỗi'
                                    : 'Chờ'}
                                </span>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* Right 7 cols: DINO-X Cropped Objects & CLIP Embeddings */}
                    <div className="md:col-span-7 space-y-3">
                      <div className="flex items-center justify-between text-xs font-extrabold text-slate-700 uppercase tracking-wider">
                        <span className="flex items-center gap-1.5">
                          <Sparkles size={14} className="text-indigo-600" aria-hidden="true" />
                          <span>Vật Thể Phát Hiện & Tự Động Crop ({detectedObjects.length})</span>
                        </span>
                      </div>

                      {detectedObjects.length === 0 ? (
                        <div className="min-h-[160px] flex flex-col items-center justify-center p-6 rounded-xl border border-dashed border-slate-300 bg-white text-center">
                          <p className="text-xs font-bold text-slate-700">
                            Chưa có vật thể nào được tách từ bài đăng này
                          </p>
                          <p className="text-[11px] text-slate-500 mt-1 max-w-sm">
                            Bạn có thể nhấn nút &quot;Quét lại AI&quot; để DINO-X phân tích lại hình ảnh.
                          </p>
                        </div>
                      ) : (
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                          {detectedObjects.map((obj, idx) => (
                            <div
                              key={obj.id || idx}
                              className="bg-white rounded-xl p-3 border border-slate-200/90 shadow-2xs flex items-center gap-3.5"
                            >
                              {obj.crop_image_url && (
                                <div
                                  onClick={() => setPreviewImage(obj.crop_image_url)}
                                  className="relative w-16 h-16 rounded-lg overflow-hidden bg-slate-100 border border-slate-200 shrink-0 cursor-pointer group"
                                  title="Xem ảnh vật thể đã crop"
                                >
                                  <img
                                    src={obj.crop_image_url}
                                    alt={obj.label}
                                    className="w-full h-full object-cover group-hover:scale-105 transition-transform"
                                  />
                                </div>
                              )}
                              <div className="flex-1 min-w-0 space-y-1">
                                <div className="flex items-center justify-between gap-1">
                                  <span className="font-extrabold text-xs text-slate-900 uppercase truncate">
                                    {obj.label}
                                  </span>
                                  {obj.is_primary && (
                                    <span className="bg-amber-100 text-amber-800 text-[10px] px-1.5 py-0.5 rounded font-bold flex items-center gap-0.5 shrink-0">
                                      <Star size={9} fill="currentColor" aria-hidden="true" />
                                      <span>Chính</span>
                                    </span>
                                  )}
                                </div>
                                <div className="text-[11px] text-slate-500 flex items-center gap-2">
                                  <span>
                                    Độ tin cậy: <strong className="text-indigo-600">{Math.round(obj.confidence * 100)}%</strong>
                                  </span>
                                </div>
                                {obj.bbox && (
                                  <p className="font-mono text-[10px] text-slate-400 truncate">
                                    Box: [{obj.bbox.map((n) => Math.round(n)).join(', ')}]
                                  </p>
                                )}
                              </div>
                              {!obj.has_embedding ? (
                                <button
                                  type="button"
                                  onClick={() => handleSingleEmbedding(obj.id)}
                                  className="px-2.5 py-1.5 bg-violet-600 hover:bg-violet-700 text-white text-[10px] font-bold rounded-lg cursor-pointer shrink-0"
                                >
                                  +Embed
                                </button>
                              ) : (
                                <span className="px-2 py-1 bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px] font-bold rounded-lg shrink-0">
                                  512D L2
                                </span>
                              )}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {/* TOP-K 4-SIGNAL MATCHING PANEL */}
                {isMatchesOpen && (
                  <div className="border-t-2 border-emerald-200 bg-gradient-to-b from-emerald-50/50 to-slate-50 p-5 space-y-4">
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                      <div>
                        <h5 className="text-sm sm:text-base font-black text-emerald-950 flex items-center gap-2 uppercase tracking-tight">
                          <GitCompare size={18} className="text-emerald-600" aria-hidden="true" />
                          <span>Top-{postMatches.length} Bài Viết Đối Ứng Tương Đồng Nhất</span>
                        </h5>
                        <p className="text-xs text-slate-600 mt-0.5">
                          Đã gộp đa góc chụp (Max s₁ & Khử trùng lặp hàng/cột) + Lọc nhóm đồ vật chuẩn (ITEM_RULES)
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setOpenMatchesPostId(null)}
                        className="self-start sm:self-auto px-3.5 py-1.5 text-xs bg-white hover:bg-slate-100 text-slate-700 border border-slate-200 rounded-xl font-bold flex items-center gap-1 shadow-2xs cursor-pointer"
                      >
                        <X size={14} aria-hidden="true" />
                        <span>Đóng kết quả</span>
                      </button>
                    </div>

                    {postMatches.length === 0 ? (
                      <div className="p-8 text-center text-sm text-slate-500 bg-white rounded-2xl border border-slate-200">
                        Không có bài đăng đối ứng nào cùng nhóm đồ vật vượt ngưỡng tương đồng (≥ 45%).
                      </div>
                    ) : (
                      <div className="space-y-3.5">
                        {postMatches.map((m, index) => {
                          const s = m.scores || {};
                          const cp = m.candidate_post || {};
                          const isCandLost = cp.post_type === 'lost';
                          const totalPct = ((s.total_score || 0) * 100).toFixed(1);

                          return (
                            <div
                              key={m.match_id}
                              className="bg-white rounded-2xl border border-emerald-200/90 p-4 sm:p-5 shadow-xs hover:shadow-md transition-all space-y-4"
                            >
                              {/* Row 1: Rank + Post Details + Total Score Highlight */}
                              <div className="flex flex-col md:flex-row md:items-start justify-between gap-4">
                                <div className="space-y-1.5 flex-1 min-w-0">
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span className="px-2.5 py-0.5 rounded-lg bg-emerald-700 text-white text-xs font-black tracking-wide">
                                      TOP #{index + 1}
                                    </span>

                                    <span
                                      className={`inline-flex items-center gap-1 text-[11px] font-bold px-2.5 py-0.5 rounded-full border ${
                                        isCandLost
                                          ? 'bg-rose-50 text-rose-700 border-rose-200'
                                          : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                                      }`}
                                    >
                                      {isCandLost ? (
                                        <>
                                          <AlertTriangle size={11} aria-hidden="true" />
                                          <span>TIN BÁO MẤT</span>
                                        </>
                                      ) : (
                                        <>
                                          <CheckCircle2 size={11} aria-hidden="true" />
                                          <span>TIN NHẶT ĐƯỢC</span>
                                        </>
                                      )}
                                    </span>

                                    {cp.category_name && (
                                      <span className="text-[11px] font-semibold bg-slate-100 text-slate-700 px-2.5 py-0.5 rounded-full border border-slate-200">
                                        {cp.category_name}
                                      </span>
                                    )}

                                    {(cp.canonical_group || s.canonical_found_group || s.canonical_lost_group) && (
                                      <span className="text-[11px] font-bold bg-violet-50 text-violet-700 px-2.5 py-0.5 rounded-full border border-violet-200">
                                        Nhóm chuẩn: {cp.canonical_group || s.canonical_found_group || s.canonical_lost_group}
                                      </span>
                                    )}

                                    {m.candidate_object?.label && (
                                      <span className="text-[11px] font-semibold bg-indigo-50 text-indigo-700 px-2.5 py-0.5 rounded-full">
                                        AI Label: {m.candidate_object.label} ({Math.round((m.candidate_object.confidence || 0) * 100)}%)
                                      </span>
                                    )}

                                    <span
                                      className={`text-[10px] font-extrabold px-2.5 py-0.5 rounded-full uppercase ${
                                        m.status === 'confirmed'
                                          ? 'bg-emerald-100 text-emerald-800 border border-emerald-300'
                                          : m.status === 'rejected'
                                          ? 'bg-rose-100 text-rose-700 border border-rose-300'
                                          : 'bg-amber-100 text-amber-800 border border-amber-300'
                                      }`}
                                    >
                                      {m.status === 'confirmed'
                                        ? 'Đã xác nhận'
                                        : m.status === 'rejected'
                                        ? 'Đã từ chối'
                                        : 'Đang chờ duyệt'}
                                    </span>
                                  </div>

                                  <h6 className="text-base sm:text-lg font-extrabold text-slate-900">
                                    {cp.title}
                                  </h6>

                                  {cp.description && (
                                    <p className="text-xs sm:text-sm text-slate-600">{cp.description}</p>
                                  )}

                                  <div className="flex flex-wrap items-center gap-4 text-xs text-slate-500 pt-0.5">
                                    <span className="flex items-center gap-1">
                                      <MapPin size={13} className="text-teal-600" aria-hidden="true" />
                                      <strong>Địa điểm:</strong> {cp.location_name || 'Không nhập'}
                                    </span>
                                    <span className="flex items-center gap-1">
                                      <Calendar size={13} className="text-amber-600" aria-hidden="true" />
                                      <strong>Thời gian:</strong>{' '}
                                      {cp.event_time
                                        ? new Date(cp.event_time).toLocaleDateString('vi-VN')
                                        : 'Không nhập'}
                                    </span>
                                    <span className="font-mono text-[11px] text-slate-400">
                                      Post ID: #{cp.id ? cp.id.slice(0, 8) : ''}
                                    </span>
                                  </div>
                                </div>

                                {/* Big Total Score Box */}
                                <div className="bg-emerald-50 border border-emerald-200 rounded-2xl px-4 py-3 text-right shrink-0 min-w-[155px]">
                                  <p className="text-[10px] font-extrabold uppercase text-emerald-700 tracking-wider">
                                    Tổng Điểm (Total Score)
                                  </p>
                                  <p className="text-2xl sm:text-3xl font-black text-emerald-700 leading-tight mt-0.5">
                                    {totalPct}%
                                  </p>
                                  <p className="text-[11px] font-mono text-emerald-800/80">
                                    Raw: {formatScoreRaw(s.total_score)} (W={s.active_weights_sum ?? 1.0})
                                  </p>
                                </div>
                              </div>

                              {/* Row 2: 5-Column Score Breakdown */}
                              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 bg-slate-50 p-3 rounded-xl border border-slate-200/80">
                                <div className="bg-emerald-600 text-white p-2.5 rounded-lg">
                                  <div className="flex items-center justify-between text-[10px] font-bold uppercase opacity-90">
                                    <span>1. Total Score</span>
                                    <span>∑W = {s.active_weights_sum ?? 1.0}</span>
                                  </div>
                                  <p className="text-lg font-black mt-0.5">{formatPercent(s.total_score)}</p>
                                  <p className="text-[10px] font-mono opacity-90">
                                    Giá trị: {formatScoreRaw(s.total_score)}
                                  </p>
                                </div>

                                <div className="bg-white p-2.5 rounded-lg border border-indigo-100">
                                  <div className="flex items-center justify-between text-[10px] font-bold text-indigo-700 uppercase">
                                    <span>2. Image Score</span>
                                    <span className="bg-indigo-50 px-1.5 py-0.2 rounded">w = 0.60</span>
                                  </div>
                                  <p className="text-lg font-black text-indigo-600 mt-0.5">
                                    {formatPercent(s.image_score)}
                                  </p>
                                  <p className="text-[10px] text-slate-500">
                                    s₁: {formatPercent(s.best_pair_image_score ?? s.image_score)} • Khớp {s.matched_views_count || 1} góc
                                  </p>
                                </div>

                                <div className="bg-white p-2.5 rounded-lg border border-violet-100">
                                  <div className="flex items-center justify-between text-[10px] font-bold text-violet-700 uppercase">
                                    <span>3. Category Score</span>
                                    <span className="bg-violet-50 px-1.5 py-0.2 rounded">w = 0.25</span>
                                  </div>
                                  <p className="text-lg font-black text-violet-600 mt-0.5">
                                    {formatPercent(s.category_score)}
                                  </p>
                                  <p
                                    className="text-[10px] text-slate-500 truncate"
                                    title={`Lost: ${s.canonical_lost_group || 'N/A'} | Found: ${s.canonical_found_group || 'N/A'}`}
                                  >
                                    {s.category_score === 1
                                      ? 'Trùng nhóm & danh mục (1.0)'
                                      : s.category_score === 0.8
                                      ? 'Trùng nhóm đồ vật (0.8)'
                                      : 'Cùng danh mục (0.5)'}
                                  </p>
                                </div>

                                <div className="bg-white p-2.5 rounded-lg border border-teal-100">
                                  <div className="flex items-center justify-between text-[10px] font-bold text-teal-700 uppercase">
                                    <span>4. Location Score</span>
                                    <span className="bg-teal-50 px-1.5 py-0.2 rounded">w = 0.08</span>
                                  </div>
                                  <p className="text-lg font-black text-teal-600 mt-0.5">
                                    {s.location_score !== null && s.location_score !== undefined
                                      ? formatPercent(s.location_score)
                                      : 'Không nhập'}
                                  </p>
                                  <p className="text-[10px] text-slate-500">
                                    {s.location_score !== null && s.location_score !== undefined
                                      ? `Sorensen-Dice: ${formatScoreRaw(s.location_score)}`
                                      : 'Rút khỏi mẫu số W'}
                                  </p>
                                </div>

                                <div className="bg-white p-2.5 rounded-lg border border-amber-100">
                                  <div className="flex items-center justify-between text-[10px] font-bold text-amber-700 uppercase">
                                    <span>5. Time Score</span>
                                    <span className="bg-amber-50 px-1.5 py-0.2 rounded">w = 0.07</span>
                                  </div>
                                  <p className="text-lg font-black text-amber-600 mt-0.5">
                                    {s.time_score !== null && s.time_score !== undefined
                                      ? formatPercent(s.time_score)
                                      : 'Không nhập'}
                                  </p>
                                  <p className="text-[10px] text-slate-500">
                                    {s.time_score !== null && s.time_score !== undefined
                                      ? `Time Decay: ${formatScoreRaw(s.time_score)}`
                                      : 'Rút khỏi mẫu số W'}
                                  </p>
                                </div>
                              </div>

                              {/* Row 3: Candidate Image Viewer & Confirm/Reject */}
                              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                                <div className="flex flex-wrap items-center gap-2">
                                  {cp.primary_image_url && (
                                    <button
                                      type="button"
                                      onClick={() => setPreviewImage(cp.primary_image_url)}
                                      className="px-3 py-1.5 text-xs font-semibold text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-lg transition-colors flex items-center gap-1.5 cursor-pointer"
                                    >
                                      <Maximize2 size={12} aria-hidden="true" />
                                      <span>Xem ảnh gốc bài đối ứng ({cp.image_urls?.length || 1} ảnh)</span>
                                    </button>
                                  )}
                                </div>

                                <div className="flex items-center gap-2">
                                  <button
                                    type="button"
                                    onClick={() => handleUpdateMatchStatus(post.id, m.match_id, 'confirmed')}
                                    disabled={m.status === 'confirmed'}
                                    className="flex items-center gap-1 px-3.5 py-1.5 text-xs font-bold bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl disabled:opacity-40 transition-all cursor-pointer"
                                  >
                                    <Check size={13} aria-hidden="true" />
                                    <span>Xác nhận đúng đồ</span>
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => handleUpdateMatchStatus(post.id, m.match_id, 'rejected')}
                                    disabled={m.status === 'rejected'}
                                    className="flex items-center gap-1 px-3.5 py-1.5 text-xs font-bold bg-slate-100 hover:bg-rose-50 text-slate-700 hover:text-rose-600 rounded-xl disabled:opacity-40 transition-all cursor-pointer"
                                  >
                                    <XCircle size={13} aria-hidden="true" />
                                    <span>Từ chối</span>
                                  </button>
                                </div>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}

      {/* Lightbox Image Modal */}
      {previewImage && (
        <div
          onClick={() => setPreviewImage(null)}
          className="fixed inset-0 z-50 bg-slate-950/85 backdrop-blur-sm flex items-center justify-center p-4"
        >
          <div
            className="relative max-w-4xl max-h-[90vh] bg-white rounded-2xl overflow-hidden shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <img
              src={previewImage}
              alt="Xem phóng to"
              className="max-h-[82vh] w-auto object-contain mx-auto"
            />
            <button
              type="button"
              aria-label="Đóng cửa sổ xem ảnh"
              onClick={() => setPreviewImage(null)}
              className="absolute top-3 right-3 p-2 bg-slate-900/75 text-white rounded-full hover:bg-slate-900 transition-colors cursor-pointer"
            >
              <X size={20} aria-hidden="true" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

export default DetectionGallery;
