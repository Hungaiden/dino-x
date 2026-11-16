import React, { useState, useEffect } from 'react';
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
  Star,
  Zap,
  Cpu,
  GitCompare,
  Check,
  XCircle,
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
        `📊 Đã đánh giá xong ${data.summary?.ready_pairs || 0}/${data.summary?.total_ground_truths || 0} cặp Ground Truth!`,
        'success'
      );
    } catch (err) {
      showNotification(`Lỗi chạy đánh giá Ground Truths: ${err.response?.data?.detail || err.message}`, 'error');
    } finally {
      setEvaluating(false);
    }
  };

  const loadData = async () => {
    try {
      setLoading(true);
      const [feedData, statsData, catData, embData, matchData] = await Promise.all([
        getDetectionFeed({
          status_filter: statusFilter,
          category_id: selectedCategory || undefined,
          search: search.trim() || undefined,
          limit: 30,
        }),
        getDetectionStats(),
        getCategories(),
        getEmbeddingStats().catch(() => null),
        getMatchingStats().catch(() => null),
      ]);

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
  };

  useEffect(() => {
    loadData();
  }, [statusFilter, selectedCategory]);

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    loadData();
  };

  const handleRunBackfill = async (limit = 5) => {
    try {
      setBackfilling(true);
      const res = await triggerBackfill(limit, false);
      showNotification(`⚡ Đã cắt vật thể AI cho ${res.successful}/${res.processed} ảnh đang chờ!`, 'success');
      loadData();
    } catch (err) {
      showNotification(`Lỗi xử lý ảnh chờ: ${err.response?.data?.detail || err.message}`, 'error');
    } finally {
      setBackfilling(false);
    }
  };

  const handleRunEmbeddingBackfill = async (limit = 200) => {
    try {
      setEmbeddingBackfilling(true);
      const res = await triggerEmbeddingBackfill(limit, false);
      showNotification(`🧠 Đã tạo Vector CLIP cho ${res.embedded} vật thể (Bỏ qua: ${res.skipped}, Lỗi: ${res.failed})!`, 'success');
      loadData();
    } catch (err) {
      showNotification(`Lỗi tạo bù Vector CLIP: ${err.response?.data?.detail || err.message}`, 'error');
    } finally {
      setEmbeddingBackfilling(false);
    }
  };

  const handleRunMatchingBackfill = async () => {
    try {
      setMatchingBackfilling(true);
      const res = await triggerMatchingBackfill(200, 10, 0.45);
      showNotification(
        `🔗 Đã ghép cặp lại ${res.posts_processed} bài đăng (Tạo mới: ${res.matches_created}, Cập nhật: ${res.matches_updated})!`,
        'success'
      );
      loadData();
    } catch (err) {
      showNotification(`Lỗi ghép cặp toàn kho bài: ${err.response?.data?.detail || err.message}`, 'error');
    } finally {
      setMatchingBackfilling(false);
    }
  };

  const handleSingleEmbedding = async (objectId) => {
    try {
      await triggerSingleEmbedding(objectId, true);
      showNotification('Đã tạo Vector CLIP 512 chiều cho vật thể thành công!', 'success');
      loadData();
    } catch (err) {
      showNotification(`Lỗi sinh vector: ${err.response?.data?.detail || err.message}`, 'error');
    }
  };

  const handleReprocessPost = async (postId) => {
    try {
      setReprocessingPostId(postId);
      await triggerPostDetection(postId, true);
      showNotification('Đã phân tích & cắt lại ảnh bằng Grounding DINO thành công!', 'success');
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
      {/* Toast notification */}
      {message && (
        <div className={`fixed top-5 right-5 z-50 px-5 py-3 rounded-2xl shadow-xl flex items-center gap-2.5 text-sm font-semibold transition-all ${
          message.type === 'success'
            ? 'bg-emerald-600 text-white shadow-emerald-200'
            : 'bg-red-600 text-white shadow-red-200'
        }`}>
          {message.type === 'success' ? <CheckCircle2 size={18} /> : <AlertCircle size={18} />}
          {message.text}
        </div>
      )}

      {/* KPI Stats Bar */}
      {stats && (
        <div className="grid grid-cols-2 sm:grid-cols-6 gap-3.5">
          <div className="bg-white p-3.5 rounded-2xl border border-gray-100 shadow-xs">
            <p className="text-[11px] text-gray-500 font-semibold uppercase">1. Tổng số ảnh</p>
            <p className="text-2xl font-black text-gray-900 mt-1">{stats.total_images}</p>
            <div className="flex items-center gap-1.5 text-xs text-emerald-600 font-semibold mt-1">
              <span>Đã quét AI: {stats.completed}</span>
            </div>
          </div>

          <div className="bg-white p-3.5 rounded-2xl border border-gray-100 shadow-xs">
            <p className="text-[11px] text-gray-500 font-semibold uppercase">2. Ảnh chờ cắt AI</p>
            <p className="text-2xl font-black text-amber-600 mt-1">{stats.pending}</p>
            <p className="text-[11px] text-gray-400 mt-1">
              {stats.pending > 0 ? 'Bấm nút Xử lý bù bên dưới' : 'Không có ảnh tồn đọng'}
            </p>
          </div>

          <div className="bg-white p-3.5 rounded-2xl border border-gray-100 shadow-xs">
            <p className="text-[11px] text-gray-500 font-semibold uppercase">3. Vật thể đã cắt (Crop)</p>
            <p className="text-2xl font-black text-indigo-600 mt-1">{stats.total_detected_objects}</p>
            <p className="text-[11px] text-indigo-500 font-medium mt-1">Tách nền bởi Grounding DINO</p>
          </div>

          <div className="bg-white p-3.5 rounded-2xl border border-purple-100 shadow-xs bg-gradient-to-br from-purple-50/30 to-transparent">
            <p className="text-[11px] text-purple-700 font-bold uppercase flex items-center gap-1">
              <Sparkles size={12} /> 4. Đã tạo Vector CLIP
            </p>
            <p className="text-2xl font-black text-purple-700 mt-1">
              {embeddingStats ? embeddingStats.embedded_objects : '...'}
            </p>
            <p className="text-[11px] text-purple-600 font-medium mt-1">Sẵn sàng tìm kiếm hình ảnh</p>
          </div>

          <div className={`p-3.5 rounded-2xl border shadow-xs transition-all ${
            embeddingStats && embeddingStats.missing_embeddings > 0
              ? 'bg-amber-50/70 border-amber-200'
              : 'bg-white border-gray-100'
          }`}>
            <p className="text-[11px] text-amber-800 font-bold uppercase flex items-center gap-1">
              <Cpu size={12} /> 5. Vật thể thiếu Vector
            </p>
            <p className={`text-2xl font-black mt-1 ${
              embeddingStats && embeddingStats.missing_embeddings > 0 ? 'text-amber-700' : 'text-gray-400'
            }`}>
              {embeddingStats ? embeddingStats.missing_embeddings : '...'}
            </p>
            <p className="text-[11px] text-amber-700/80 font-medium mt-1">
              {embeddingStats && embeddingStats.missing_embeddings > 0 ? 'Bấm Tạo bù Vector bên dưới' : '✓ Đã đủ Vector 100%'}
            </p>
          </div>

          <div className="bg-white p-3.5 rounded-2xl border border-emerald-100 shadow-xs bg-gradient-to-br from-emerald-50/40 to-transparent">
            <p className="text-[11px] text-emerald-700 font-bold uppercase flex items-center gap-1">
              <GitCompare size={12} /> 6. Cặp Gợi Ý Khớp Đồ
            </p>
            <p className="text-2xl font-black text-emerald-700 mt-1">
              {matchingStats ? matchingStats.total_matches : '...'}
            </p>
            <p className="text-[11px] text-emerald-600 font-medium mt-1">
              Đã xác nhận đúng đồ: {matchingStats ? matchingStats.confirmed : 0}
            </p>
          </div>
        </div>
      )}

      {/* Quick User Guide Banner */}
      <div className="bg-indigo-50/80 border border-indigo-200/80 rounded-2xl px-4 py-3 text-xs text-indigo-950 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div>
          <strong>💡 Hướng dẫn thao tác:</strong> Ở mỗi bài đăng bên dưới, bấm nút màu xanh lá <strong>&ldquo;🔍 Tìm Bài Nhặt Được / Báo Mất Khớp Nhất&rdquo;</strong> để tìm đồ thất lạc, hoặc bấm nút màu cam <strong>&ldquo;📊 Chấm Điểm Độ Chính Xác AI&rdquo;</strong> ở góc phải để xem báo cáo thực nghiệm.
        </div>
      </div>

      {/* Actions and Filter Toolbar */}
      <div className="bg-white p-4 rounded-2xl border border-gray-100 shadow-xs flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3 flex-1">
          <form onSubmit={handleSearchSubmit} className="relative min-w-[200px] flex-1">
            <Search size={16} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-gray-400" />
            <input
              type="text"
              placeholder="Tìm theo tiêu đề, mô tả, địa điểm..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full pl-9 pr-4 py-2 text-xs sm:text-sm border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-indigo-300"
            />
          </form>

          <select
            value={selectedCategory}
            onChange={(e) => setSelectedCategory(e.target.value)}
            className="px-3 py-2 text-xs sm:text-sm border border-gray-200 rounded-xl bg-white focus:outline-none focus:ring-2 focus:ring-indigo-300"
          >
            <option value="">📂 Tất cả danh mục</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.icon || '🏷️'} {c.name_vi || c.name}
              </option>
            ))}
          </select>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-2 text-xs sm:text-sm border border-gray-200 rounded-xl bg-white focus:outline-none focus:ring-2 focus:ring-indigo-300 font-medium"
          >
            <option value="all">🔍 Tất cả bài đăng</option>
            <option value="detected_only">✨ Bài đã cắt được vật thể AI</option>
            <option value="pending_only">⏳ Bài đang chờ cắt ảnh AI</option>
            <option value="failed_only">⚠️ Bài bị lỗi xử lý ảnh</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 flex-shrink-0">
          <button
            onClick={() => handleRunBackfill(5)}
            disabled={backfilling}
            className="flex items-center gap-1.5 px-3.5 py-2 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white text-xs sm:text-sm font-bold rounded-xl shadow-xs transition-all active:scale-95 disabled:opacity-50"
            title="Chạy AI Grounding DINO cắt vật thể bù cho các ảnh cũ đang ở trạng thái chờ (pending/failed)"
          >
            <Zap size={15} className={backfilling ? 'animate-bounce' : ''} />
            {backfilling ? 'Đang cắt ảnh AI...' : `⚡ Xử Lý Bù Ảnh Chờ (${stats?.pending || 0})`}
          </button>

          <button
            onClick={() => handleRunEmbeddingBackfill(200)}
            disabled={embeddingBackfilling || (embeddingStats && embeddingStats.missing_embeddings === 0)}
            className="flex items-center gap-1.5 px-3.5 py-2 bg-gradient-to-r from-purple-600 to-pink-600 hover:from-purple-700 hover:to-pink-700 text-white text-xs sm:text-sm font-bold rounded-xl shadow-xs transition-all active:scale-95 disabled:opacity-40"
            title="Tạo bù Vector CLIP 512 chiều cho các vật thể đã cắt ảnh nhưng chưa có vector"
          >
            <Cpu size={15} className={embeddingBackfilling ? 'animate-spin' : ''} />
            {embeddingBackfilling
              ? 'Đang tạo Vector...'
              : `🧠 Tạo Bù Vector Thiếu (${embeddingStats ? embeddingStats.missing_embeddings : 0})`}
          </button>

          <button
            onClick={handleRunMatchingBackfill}
            disabled={matchingBackfilling}
            className="flex items-center gap-1.5 px-3.5 py-2 bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 text-white text-xs sm:text-sm font-bold rounded-xl shadow-xs transition-all active:scale-95 disabled:opacity-50"
            title="Tính toán và cập nhật lại toàn bộ các cặp ghép đôi Mất - Nhặt trong toàn hệ thống"
          >
            <GitCompare size={15} className={matchingBackfilling ? 'animate-spin' : ''} />
            {matchingBackfilling ? 'Đang ghép cặp...' : '🔗 Ghép Cặp Lại Toàn Kho Bài'}
          </button>

          <button
            onClick={handleRunEvaluation}
            disabled={evaluating}
            className="flex items-center gap-1.5 px-3.5 py-2 bg-gradient-to-r from-amber-500 to-orange-600 hover:from-amber-600 hover:to-orange-700 text-white text-xs sm:text-sm font-extrabold rounded-xl shadow-xs transition-all active:scale-95 disabled:opacity-50"
            title="Chấm điểm độ chính xác của thuật toán trên 37 cặp đáp án chuẩn (Hit@1, MRR, NDCG, Ablation Study)"
          >
            <Star size={15} className={evaluating ? 'animate-spin' : ''} fill="currentColor" />
            {evaluating ? 'Đang chấm điểm...' : '📊 Chấm Điểm Độ Chính Xác AI'}
          </button>

          <button
            onClick={loadData}
            disabled={loading}
            className="p-2 text-gray-500 hover:text-indigo-600 hover:bg-indigo-50 rounded-xl transition-all"
            title="Tải lại danh sách bài đăng"
          >
            <RefreshCw size={18} className={loading ? 'animate-spin text-indigo-600' : ''} />
          </button>
        </div>
      </div>

      {/* BẢNG BÁO CÁO ĐÁNH GIÁ MÔ HÌNH TRÊN BẢNG GROUND_TRUTHS */}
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
            <div className="bg-gradient-to-r from-amber-500 to-orange-600 px-5 py-4 text-white flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h3 className="text-base sm:text-lg font-black uppercase tracking-wide flex items-center gap-2">
                  📊 Báo Cáo Đánh Giá Định Lượng Mô Hình Matching (Ground Truth Benchmark)
                </h3>
                <p className="text-xs text-amber-100 mt-0.5">
                  Tổng cặp Ground Truth: <strong>{evalData.summary?.total_ground_truths}</strong> • Đủ vector đánh giá: <strong>{evalData.summary?.ready_pairs}</strong> • Kho ứng viên: <strong>{evalData.summary?.candidate_lost_posts_pool} Lost × {evalData.summary?.candidate_found_posts_pool} Found</strong>
                </p>
              </div>

              <div className="flex items-center gap-2">
                <select
                  value={evalDirection}
                  onChange={(e) => setEvalDirection(e.target.value)}
                  className="px-3 py-1.5 text-xs font-bold bg-white text-gray-900 rounded-xl border-0 focus:outline-none"
                >
                  <option value="lost_to_found">Chiều: Bài Mất → Tìm Bài Nhặt (Lost → Found)</option>
                  <option value="found_to_lost">Chiều: Bài Nhặt → Tìm Bài Mất (Found → Lost)</option>
                  <option value="bidirectional">Trung bình cả 2 chiều (Bidirectional)</option>
                </select>
                <button
                  onClick={() => setShowEvalPanel(false)}
                  className="px-3 py-1.5 bg-black/20 hover:bg-black/30 text-white text-xs font-bold rounded-xl flex items-center gap-1"
                >
                  <X size={14} /> Đóng
                </button>
              </div>
            </div>

            <div className="p-5 space-y-6">
              {/* 1. Bộ 4 Nhóm Chỉ Số Cốt Lõi */}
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
                      {formatPercent(activeMetrics.hit_at_5)} <span className="text-xs font-bold text-gray-400">/</span> {formatPercent(activeMetrics.hit_at_10)}
                    </p>
                    <p className="text-[11px] text-indigo-700 font-semibold mt-0.5">
                      Top-5: {activeMetrics.count_at_5} • Top-10: {activeMetrics.count_at_10}
                    </p>
                  </div>

                  <div className="bg-purple-50 border border-purple-200 p-3.5 rounded-xl">
                    <p className="text-[10px] font-extrabold text-purple-800 uppercase">MRR (Mean Reciprocal Rank)</p>
                    <p className="text-2xl font-black text-purple-700 mt-1">{formatPercent(activeMetrics.mrr)}</p>
                    <p className="text-[11px] font-mono text-purple-700 mt-0.5">
                      Raw MRR: {formatScoreRaw(activeMetrics.mrr)}
                    </p>
                  </div>

                  <div className="bg-blue-50 border border-blue-200 p-3.5 rounded-xl">
                    <p className="text-[10px] font-extrabold text-blue-800 uppercase">NDCG@5 / NDCG@10</p>
                    <p className="text-xl font-black text-blue-700 mt-1">
                      {formatPercent(activeMetrics.ndcg_at_5)} <span className="text-xs font-bold text-gray-400">/</span> {formatPercent(activeMetrics.ndcg_at_10)}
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

              {/* 2. Bảng Thực Nghiệm Cắt Bỏ Thành Phần (Ablation Study Table) */}
              {evalData.ablation_study && (
                <div className="space-y-2">
                  <h4 className="text-xs sm:text-sm font-black text-gray-900 uppercase">
                    🔬 Bảng So Sánh Hiệu Quả Các Cấu Hình Công Thức (Ablation Study)
                  </h4>
                  <div className="overflow-x-auto rounded-xl border border-gray-200">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead>
                        <tr className="bg-gray-100 text-gray-700 font-extrabold uppercase text-[11px]">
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
                      <tbody className="divide-y divide-gray-100">
                        {evalData.ablation_study.map((row) => {
                          const m = row[evalDirection] || row.lost_to_found;
                          const isFull = row.config_key === 'c4_full';
                          return (
                            <tr
                              key={row.config_key}
                              className={isFull ? 'bg-emerald-50/70 font-bold text-emerald-950' : 'hover:bg-gray-50'}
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
                              <td className="py-2.5 px-3 text-center font-mono font-extrabold text-purple-700">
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

              {/* 3. Bảng Truy Vết Chi Tiết Từng Cặp Trong ground_truths */}
              {evalData.pair_details && (
                <div className="space-y-2">
                  <h4 className="text-xs sm:text-sm font-black text-gray-900 uppercase">
                    📋 Chi Tiết Đánh Giá Từng Cặp Đáp Án Chuẩn Trong Bảng ground_truths ({evalData.pair_details.length} cặp)
                  </h4>
                  <div className="overflow-x-auto max-h-[420px] overflow-y-auto rounded-xl border border-gray-200">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead className="sticky top-0 bg-gray-100 text-gray-700 font-extrabold uppercase text-[10px] z-10">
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
                      <tbody className="divide-y divide-gray-100">
                        {evalData.pair_details.map((item, idx) => {
                          const s = item.scores || {};
                          const r1 = item.rank_lost_to_found;
                          const r2 = item.rank_found_to_lost;
                          return (
                            <tr key={item.ground_truth_id} className="hover:bg-gray-50">
                              <td className="py-2.5 px-3 font-mono text-gray-400">{idx + 1}</td>
                              <td className="py-2.5 px-3">
                                <p className="font-bold text-gray-900">{item.lost_post?.title}</p>
                                <p className="text-[10px] text-gray-500">
                                  Nhóm: <strong>{item.lost_post?.canonical_group || 'N/A'}</strong> • 📍 {item.lost_post?.location_name || 'N/A'}
                                </p>
                              </td>
                              <td className="py-2.5 px-3">
                                <p className="font-bold text-gray-900">{item.found_post?.title}</p>
                                <p className="text-[10px] text-gray-500">
                                  Nhóm: <strong>{item.found_post?.canonical_group || 'N/A'}</strong> • 📍 {item.found_post?.location_name || 'N/A'}
                                </p>
                                {item.top1_competitor && r1 !== 1 && (
                                  <p className="text-[10px] text-amber-700 mt-0.5">
                                    ⚠️ Đứng #1 hiện tại: &quot;{item.top1_competitor.title}&quot; ({formatPercent(item.top1_competitor.score)})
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
                                  <span className="px-2 py-0.5 bg-red-100 text-red-700 rounded-full font-bold text-[11px]">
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
                                  <span className="px-2 py-0.5 bg-gray-100 text-gray-700 rounded-full font-bold text-[11px]">
                                    #{r2}
                                  </span>
                                ) : (
                                  <span className="px-2 py-0.5 bg-red-100 text-red-700 rounded-full font-bold text-[11px]">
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
                              <td className="py-2.5 px-3 text-center text-purple-600 font-bold">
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

      {/* Clean Post Feed (Không bày ảnh tràn lan mặc định) */}
      {loading ? (
        <div className="p-16 text-center text-gray-400 font-medium bg-white rounded-2xl border border-gray-100">
          <div className="w-8 h-8 border-3 border-indigo-600 border-t-transparent rounded-full animate-spin mx-auto mb-3"></div>
          Đang tải danh sách bài đăng...
        </div>
      ) : feed.length === 0 ? (
        <div className="p-16 text-center text-gray-400 bg-white rounded-2xl border border-dashed border-gray-200">
          Không tìm thấy bài đăng nào phù hợp với bộ lọc.
        </div>
      ) : (
        <div className="space-y-3.5">
          {feed.map((post) => {
            const isLost = post.post_type === 'lost';
            const isReprocessing = reprocessingPostId === post.id;
            const isMatching = matchingPostId === post.id;
            const postMatches = postMatchesMap[post.id] || [];
            const isMatchesOpen = openMatchesPostId === post.id;
            const isVisualsOpen = expandedVisualsPostId === post.id;
            const images = post.images || [];
            const detectedObjects = post.detected_objects || [];
            const uniqueLabels = [...new Set(detectedObjects.map((o) => o.label).filter(Boolean))];
            const embeddedCount = detectedObjects.filter((o) => o.has_embedding).length;

            return (
              <div
                key={post.id}
                className={`bg-white rounded-2xl border transition-all overflow-hidden ${
                  isMatchesOpen
                    ? 'border-emerald-400 shadow-md ring-2 ring-emerald-100'
                    : 'border-gray-200/80 shadow-xs hover:border-gray-300'
                }`}
              >
                {/* Clean Post Card Row (Không hiển thị khung ảnh to chiếm chỗ) */}
                <div className="p-4 sm:p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
                  <div className="space-y-2 flex-1 min-w-0">
                    {/* Badges Row */}
                    <div className="flex flex-wrap items-center gap-2">
                      <span className={`text-[11px] font-extrabold px-2.5 py-0.5 rounded-full ${
                        isLost ? 'bg-red-100 text-red-700' : 'bg-emerald-100 text-emerald-700'
                      }`}>
                        {isLost ? '🔴 BÀI BÁO MẤT' : '🟢 BÀI NHẶT ĐƯỢC'}
                      </span>

                      <span className="text-[11px] font-semibold text-gray-700 bg-gray-100 border border-gray-200 px-2.5 py-0.5 rounded-full flex items-center gap-1">
                        <Tag size={11} />
                        {post.category?.name_vi || post.category?.name || 'Khác'}
                      </span>

                      {uniqueLabels.length > 0 && (
                        <span className="text-[11px] font-bold text-indigo-700 bg-indigo-50 border border-indigo-200/80 px-2.5 py-0.5 rounded-full flex items-center gap-1">
                          <Sparkles size={11} />
                          Vật thể AI cắt: {uniqueLabels.join(', ')}
                        </span>
                      )}

                      <span className={`text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${
                        embeddedCount > 0
                          ? 'bg-purple-50 text-purple-700 border-purple-200'
                          : 'bg-amber-50 text-amber-700 border-amber-200'
                      }`}>
                        {embeddedCount > 0
                          ? `✓ Đã có ${embeddedCount}/${detectedObjects.length} Vector CLIP (${images.length} ảnh)`
                          : `⏳ ${images.length} ảnh (chưa có vector)`}
                      </span>

                      <span className="text-[11px] text-gray-400 font-mono">
                        #{post.id.slice(0, 8)}
                      </span>
                    </div>

                    {/* Title & Description */}
                    <div>
                      <h4 className="text-base sm:text-lg font-extrabold text-gray-900">
                        {post.title}
                      </h4>
                      {post.description && (
                        <p className="text-xs sm:text-sm text-gray-600 mt-0.5 line-clamp-2">
                          {post.description}
                        </p>
                      )}
                    </div>

                    {/* Metadata Row */}
                    <div className="flex flex-wrap items-center gap-4 text-xs text-gray-500 font-medium">
                      <span className="flex items-center gap-1">
                        <MapPin size={13} className="text-teal-600" />
                        {post.location_name || 'Chưa ghi địa điểm'}
                      </span>
                      <span className="flex items-center gap-1">
                        <Calendar size={13} className="text-amber-600" />
                        {post.event_time
                          ? new Date(post.event_time).toLocaleDateString('vi-VN')
                          : 'Chưa ghi ngày xảy ra'}
                      </span>
                    </div>
                  </div>

                  {/* Action Buttons */}
                  <div className="flex flex-wrap items-center gap-2 flex-shrink-0">
                    <button
                      onClick={() => handleFindMatchesForPost(post.id)}
                      disabled={isMatching}
                      className="flex items-center gap-1.5 px-4 py-2 text-xs sm:text-sm font-extrabold text-white bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 rounded-xl shadow-xs transition-all active:scale-95 disabled:opacity-50"
                      title="So sánh hình ảnh + danh mục + vị trí + thời gian để tìm các bài đăng đối ứng khớp nhất"
                    >
                      <GitCompare size={15} className={isMatching ? 'animate-spin' : ''} />
                      {isMatching
                        ? 'Đang tìm bài khớp...'
                        : isLost
                        ? '🔍 Tìm Bài Nhặt Được Khớp Nhất'
                        : '🔍 Tìm Người Báo Mất Khớp Nhất'}
                    </button>

                    <button
                      onClick={() =>
                        setExpandedVisualsPostId(isVisualsOpen ? null : post.id)
                      }
                      className={`px-3 py-2 text-xs font-bold rounded-xl border transition-all ${
                        isVisualsOpen
                          ? 'bg-gray-800 text-white border-gray-800'
                          : 'bg-gray-50 hover:bg-gray-100 text-gray-700 border-gray-200'
                      }`}
                      title="Mở xem ảnh vật thể đã được Grounding DINO cắt rời khỏi nền và thông số tọa độ BBox"
                    >
                      {isVisualsOpen
                        ? 'Ẩn Ảnh AI Đã Cắt ▲'
                        : `🖼️ Xem Ảnh AI Đã Cắt (${images.length} ảnh)`}
                    </button>

                    <button
                      onClick={() => handleReprocessPost(post.id)}
                      disabled={isReprocessing}
                      className="flex items-center gap-1 px-3 py-2 text-xs font-semibold text-indigo-600 hover:text-indigo-700 bg-indigo-50 hover:bg-indigo-100 rounded-xl transition-all border border-indigo-200/60 disabled:opacity-50"
                      title="Gọi lại Grounding DINO cắt lại ảnh và tạo lại Vector CLIP cho bài đăng này"
                    >
                      <RefreshCw size={13} className={isReprocessing ? 'animate-spin' : ''} />
                      {isReprocessing ? 'Đang cắt lại...' : '🔄 Phân Tích Lại Ảnh Này'}
                    </button>
                  </div>
                </div>

                {/* Collapsible AI Detection Details */}
                {isVisualsOpen && (
                  <div className="px-5 py-4 bg-gray-50 border-t border-gray-200/70 space-y-3">
                    <div className="flex items-center justify-between">
                      <p className="text-xs font-bold text-gray-700 uppercase">
                        Ảnh vật thể Grounding DINO đã tách khỏi nền ({detectedObjects.length} vật thể từ {images.length} ảnh gốc)
                      </p>
                      <button
                        onClick={() => setExpandedVisualsPostId(null)}
                        className="text-xs text-gray-500 hover:text-gray-800 font-semibold"
                      >
                        Thu gọn ▲
                      </button>
                    </div>

                    <div className="flex flex-wrap gap-2.5">
                      {detectedObjects.map((obj, idx) => (
                        <div
                          key={obj.id || idx}
                          className="bg-white rounded-xl px-3 py-2 border border-gray-200 flex items-center gap-3 text-xs shadow-2xs"
                        >
                          {obj.crop_image_url && (
                            <button
                              onClick={() => setPreviewImage(obj.crop_image_url)}
                              className="px-2 py-1 bg-indigo-50 text-indigo-700 font-bold rounded-lg hover:bg-indigo-100 transition-colors flex items-center gap-1"
                            >
                              <Maximize2 size={11} /> Xem ảnh #{idx + 1}
                            </button>
                          )}
                          <div>
                            <div className="font-extrabold text-gray-900 uppercase flex items-center gap-1.5">
                              <span>{obj.label}</span>
                              {obj.is_primary && (
                                <span className="bg-amber-100 text-amber-800 text-[10px] px-1.5 py-0.2 rounded font-bold flex items-center gap-0.5">
                                  <Star size={9} fill="currentColor" /> Chính
                                </span>
                              )}
                            </div>
                            <div className="text-[11px] text-gray-500 flex items-center gap-2 mt-0.5">
                              <span>Confidence: <strong>{Math.round(obj.confidence * 100)}%</strong></span>
                              {obj.bbox && (
                                <span className="font-mono text-[10px] text-gray-400">
                                  Box: [{obj.bbox.map((n) => Math.round(n)).join(', ')}]
                                </span>
                              )}
                            </div>
                          </div>
                          {!obj.has_embedding && (
                            <button
                              onClick={() => handleSingleEmbedding(obj.id)}
                              className="px-2 py-1 bg-purple-600 text-white text-[10px] font-bold rounded-lg hover:bg-purple-700"
                            >
                              +Embed
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* TOP-K MATCHING POSTS PANEL (Hiển thị bài viết tương đồng dễ nhìn + Đầy đủ các chỉ số) */}
                {isMatchesOpen && (
                  <div className="border-t-2 border-emerald-200 bg-gradient-to-b from-emerald-50/50 to-slate-50 p-5 space-y-4">
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                      <div>
                        <h5 className="text-sm sm:text-base font-black text-emerald-900 flex items-center gap-2 uppercase tracking-tight">
                          <GitCompare size={18} className="text-emerald-600" />
                          Top-{postMatches.length} Bài Viết Đối Ứng Tương Đồng Nhất
                        </h5>
                        <p className="text-xs text-gray-600 mt-0.5">
                          Đã gộp đa góc chụp (Chọn Max s₁ & Gạch Hàng/Cột) + Lọc đúng nhóm đồ vật (ITEM_RULES) • Khử trùng lặp 1 bài = 1 kết quả
                        </p>
                      </div>
                      <button
                        onClick={() => setOpenMatchesPostId(null)}
                        className="self-start sm:self-auto px-3 py-1.5 text-xs bg-white hover:bg-gray-100 text-gray-700 border border-gray-200 rounded-xl font-bold flex items-center gap-1 shadow-2xs"
                      >
                        <X size={14} /> Đóng bảng kết quả
                      </button>
                    </div>

                    {postMatches.length === 0 ? (
                      <div className="p-8 text-center text-sm text-gray-500 bg-white rounded-2xl border border-gray-200">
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

                                    <span className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full ${
                                      isCandLost ? 'bg-red-100 text-red-700' : 'bg-emerald-100 text-emerald-700'
                                    }`}>
                                      {isCandLost ? '🔴 BÀI BÁO MẤT' : '🟢 BÀI NHẶT ĐƯỢC'}
                                    </span>

                                    {cp.category_name && (
                                      <span className="text-[11px] font-semibold bg-gray-100 text-gray-700 px-2.5 py-0.5 rounded-full border border-gray-200">
                                        📂 {cp.category_name}
                                      </span>
                                    )}

                                    {(cp.canonical_group || s.canonical_found_group || s.canonical_lost_group) && (
                                      <span className="text-[11px] font-bold bg-purple-50 text-purple-700 px-2.5 py-0.5 rounded-full border border-purple-200">
                                        🎯 Nhóm chuẩn: {cp.canonical_group || s.canonical_found_group || s.canonical_lost_group}
                                      </span>
                                    )}

                                    {m.candidate_object?.label && (
                                      <span className="text-[11px] font-semibold bg-indigo-50 text-indigo-700 px-2.5 py-0.5 rounded-full">
                                        AI Label: {m.candidate_object.label} ({Math.round((m.candidate_object.confidence || 0) * 100)}%)
                                      </span>
                                    )}

                                    <span className={`text-[10px] font-extrabold px-2 py-0.5 rounded-full uppercase ${
                                      m.status === 'confirmed'
                                        ? 'bg-emerald-100 text-emerald-800 border border-emerald-300'
                                        : m.status === 'rejected'
                                        ? 'bg-red-100 text-red-700 border border-red-300'
                                        : 'bg-amber-100 text-amber-800 border border-amber-300'
                                    }`}>
                                      {m.status === 'confirmed'
                                        ? '✓ Đã xác nhận'
                                        : m.status === 'rejected'
                                        ? '✕ Đã từ chối'
                                        : '⏳ Đang chờ duyệt'}
                                    </span>
                                  </div>

                                  <h6 className="text-base sm:text-lg font-extrabold text-gray-900">
                                    {cp.title}
                                  </h6>

                                  {cp.description && (
                                    <p className="text-xs sm:text-sm text-gray-600">
                                      {cp.description}
                                    </p>
                                  )}

                                  <div className="flex flex-wrap items-center gap-4 text-xs text-gray-500 pt-0.5">
                                    <span className="flex items-center gap-1">
                                      <MapPin size={13} className="text-teal-600" />
                                      <strong>Địa điểm:</strong> {cp.location_name || 'Không nhập'}
                                    </span>
                                    <span className="flex items-center gap-1">
                                      <Calendar size={13} className="text-amber-600" />
                                      <strong>Thời gian:</strong>{' '}
                                      {cp.event_time
                                        ? new Date(cp.event_time).toLocaleDateString('vi-VN')
                                        : 'Không nhập'}
                                    </span>
                                    <span className="font-mono text-[11px] text-gray-400">
                                      Post ID: #{cp.id ? cp.id.slice(0, 8) : ''}
                                    </span>
                                  </div>
                                </div>

                                {/* Big Total Score Box */}
                                <div className="bg-emerald-50 border border-emerald-200 rounded-2xl px-4 py-3 text-right flex-shrink-0 min-w-[155px]">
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

                              {/* Row 2: Full 5-Column Score Breakdown (Hiện tất cả các chỉ số đã tính + Total) */}
                              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 bg-slate-50 p-3 rounded-xl border border-slate-200/80">
                                {/* 1. TOTAL SCORE */}
                                <div className="bg-emerald-600 text-white p-2.5 rounded-lg">
                                  <div className="flex items-center justify-between text-[10px] font-bold uppercase opacity-90">
                                    <span>1. Total Score</span>
                                    <span>∑W = {s.active_weights_sum ?? 1.0}</span>
                                  </div>
                                  <p className="text-lg font-black mt-0.5">
                                    {formatPercent(s.total_score)}
                                  </p>
                                  <p className="text-[10px] font-mono opacity-90">
                                    Giá trị: {formatScoreRaw(s.total_score)}
                                  </p>
                                </div>

                                {/* 2. IMAGE SCORE */}
                                <div className="bg-white p-2.5 rounded-lg border border-indigo-100">
                                  <div className="flex items-center justify-between text-[10px] font-bold text-indigo-700 uppercase">
                                    <span>2. Image Score</span>
                                    <span className="bg-indigo-50 px-1.5 py-0.2 rounded">w = 0.60</span>
                                  </div>
                                  <p className="text-lg font-black text-indigo-600 mt-0.5">
                                    {formatPercent(s.image_score)}
                                  </p>
                                  <p className="text-[10px] text-gray-500">
                                    s₁: {formatPercent(s.best_pair_image_score ?? s.image_score)} • Khớp {s.matched_views_count || 1} góc
                                  </p>
                                </div>

                                {/* 3. CATEGORY SCORE */}
                                <div className="bg-white p-2.5 rounded-lg border border-purple-100">
                                  <div className="flex items-center justify-between text-[10px] font-bold text-purple-700 uppercase">
                                    <span>3. Category Score</span>
                                    <span className="bg-purple-50 px-1.5 py-0.2 rounded">w = 0.25</span>
                                  </div>
                                  <p className="text-lg font-black text-purple-600 mt-0.5">
                                    {formatPercent(s.category_score)}
                                  </p>
                                  <p className="text-[10px] text-gray-500 truncate" title={`Lost: ${s.canonical_lost_group || 'N/A'} | Found: ${s.canonical_found_group || 'N/A'}`}>
                                    {s.category_score === 1
                                      ? 'Trùng nhóm & danh mục (1.0)'
                                      : s.category_score === 0.8
                                      ? 'Trùng nhóm đồ vật (0.8)'
                                      : 'Cùng danh mục (0.5)'}
                                  </p>
                                </div>

                                {/* 4. LOCATION SCORE */}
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
                                  <p className="text-[10px] text-gray-500">
                                    {s.location_score !== null && s.location_score !== undefined
                                      ? `Sorensen-Dice: ${formatScoreRaw(s.location_score)}`
                                      : 'Rút khỏi mẫu số W'}
                                  </p>
                                </div>

                                {/* 5. TIME SCORE */}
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
                                  <p className="text-[10px] text-gray-500">
                                    {s.time_score !== null && s.time_score !== undefined
                                      ? `Time Decay: ${formatScoreRaw(s.time_score)}`
                                      : 'Rút khỏi mẫu số W'}
                                  </p>
                                </div>
                              </div>

                              {/* Row 3: Optional Image Viewer Modal Button & Confirm/Reject Actions */}
                              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                                <div className="flex flex-wrap items-center gap-2">
                                  {cp.primary_image_url && (
                                    <button
                                      onClick={() => setPreviewImage(cp.primary_image_url)}
                                      className="px-3 py-1.5 text-xs font-semibold text-gray-700 bg-gray-100 hover:bg-gray-200 rounded-lg transition-colors flex items-center gap-1.5"
                                    >
                                      <Maximize2 size={12} /> Xem ảnh gốc bài đối ứng ({cp.image_urls?.length || 1} ảnh)
                                    </button>
                                  )}
                                </div>

                                <div className="flex items-center gap-2">
                                  <button
                                    onClick={() => handleUpdateMatchStatus(post.id, m.match_id, 'confirmed')}
                                    disabled={m.status === 'confirmed'}
                                    className="flex items-center gap-1 px-3.5 py-1.5 text-xs font-bold bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl disabled:opacity-40 transition-all"
                                  >
                                    <Check size={13} /> Xác nhận đúng đồ
                                  </button>
                                  <button
                                    onClick={() => handleUpdateMatchStatus(post.id, m.match_id, 'rejected')}
                                    disabled={m.status === 'rejected'}
                                    className="flex items-center gap-1 px-3.5 py-1.5 text-xs font-bold bg-gray-100 hover:bg-red-50 text-gray-700 hover:text-red-600 rounded-xl disabled:opacity-40 transition-all"
                                  >
                                    <XCircle size={13} /> Từ chối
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
              </div>
            );
          })}
        </div>
      )}

      {/* Lightbox Modal (Chỉ mở khi người dùng chủ động bấm nút "Xem ảnh") */}
      {previewImage && (
        <div
          onClick={() => setPreviewImage(null)}
          className="fixed inset-0 z-50 bg-black/80 backdrop-blur-xs flex items-center justify-center p-4"
        >
          <div className="relative max-w-4xl max-h-[90vh] bg-white rounded-2xl overflow-hidden shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <img
              src={previewImage}
              alt="zoom"
              className="max-h-[80vh] w-auto object-contain mx-auto"
            />
            <button
              onClick={() => setPreviewImage(null)}
              className="absolute top-3 right-3 p-2 bg-black/60 text-white rounded-full hover:bg-black/90 transition-colors"
            >
              <X size={20} />
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

export default DetectionGallery;
