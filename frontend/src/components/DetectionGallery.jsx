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

const GROUP_A_ALGORITHMS = [
  { key: 'max_cosine', shortName: '1. Max Cosine', fullName: '1. Max Cosine (Cặp ảnh lớn nhất 1-1)' },
  { key: 'mean_embedding', shortName: '2. Mean Embedding', fullName: '2. Mean Embedding (Vector trung bình L2)' },
  { key: 'topk_average', shortName: '3. Top-K Average', fullName: '3. Top-K Average (Trung bình Top-3 cặp cao nhất)' },
  { key: 'greedy_bipartite', shortName: '4. Greedy Bipartite', fullName: '4. Greedy Bipartite (Gạch Hàng/Cột - Trung bình cặp độc lập)' },
  { key: 'greedy_bipartite_bonus', shortName: '5. Bipartite + Bonus', fullName: '5. Greedy Bipartite + Consensus Bonus' },
];

const EVALUATION_SPLITS = [
  { key: 'all', shortName: 'Toàn Bộ (Full-68)', desc: '68 cặp (136 truy vấn) / Bể 245 bài' },
  { key: 'val_disjoint', shortName: 'Val-34 (Bể Cô Lập)', desc: '34 cặp (68 truy vấn) / Bể Val 123 bài' },
  { key: 'test_disjoint', shortName: 'Test-34 (Bể Cô Lập)', desc: '34 cặp (68 truy vấn) / Bể Test 122 bài (0% trùng Val)' },
  { key: 'val_open', shortName: 'Val-34 (Bể Mở)', desc: '34 cặp (68 truy vấn) / Bể 245 bài' },
  { key: 'test_open', shortName: 'Test-34 (Bể Mở)', desc: '34 cặp (68 truy vấn) / Bể 245 bài' },
];

const GROUP_B_COMBINATIONS = [
  { key: 'img_only', shortName: '1. Image Only', fullName: '1. Image Only (Thuần hình ảnh)' },
  { key: 'img_cat', shortName: '2. Img + Cat', fullName: '2. Image + Category (Ảnh + Danh mục)' },
  { key: 'img_loc', shortName: '3. Img + Loc', fullName: '3. Image + Location (Ảnh + Địa điểm)' },
  { key: 'img_time', shortName: '4. Img + Time', fullName: '4. Image + Time (Ảnh + Thời gian)' },
  { key: 'img_cat_loc', shortName: '5. Img+Cat+Loc', fullName: '5. Image + Category + Location (Ảnh + Danh mục + Địa điểm)' },
  { key: 'img_cat_time', shortName: '6. Img+Cat+Time', fullName: '6. Image + Category + Time (Ảnh + Danh mục + Thời gian)' },
  { key: 'img_loc_time', shortName: '7. Img+Loc+Time', fullName: '7. Image + Location + Time (Ảnh + Địa điểm + Thời gian)' },
  { key: 'full_model', shortName: '8. Full Model', fullName: '8. Full Model (Image + Category + Location + Time)' },
];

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
  const [selectedAlgorithm, setSelectedAlgorithm] = useState('greedy_bipartite');
  const [selectedCombo, setSelectedCombo] = useState('full_model');
  const [selectedSplit, setSelectedSplit] = useState('all');
  const [detailViewMode, setDetailViewMode] = useState('group_b');
  const [showFullMatrix, setShowFullMatrix] = useState(false);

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
  const [showEvalPanel, setShowEvalPanel] = useState(true);
  const [evalDirection, setEvalDirection] = useState('lost_to_found');
  const [pairFilter, setPairFilter] = useState('all');

  const showNotification = (text, type = 'success') => {
    setMessage({ text, type });
    setTimeout(() => setMessage(null), 4000);
  };

  const handleRunEvaluation = async (algoOverride, comboOverride, splitOverride) => {
    const algo = typeof algoOverride === 'string' ? algoOverride : selectedAlgorithm;
    const combo = typeof comboOverride === 'string' ? comboOverride : selectedCombo;
    const split = typeof splitOverride === 'string' ? splitOverride : selectedSplit;
    try {
      setEvaluating(true);
      const data = await evaluateGroundTruths(algo, combo, split);
      setEvalData(data);
      setShowEvalPanel(true);
      showNotification(
        `📊 Đã chạy thực nghiệm 5 thuật toán (Nhóm A) × 8 tổ hợp (Nhóm B) trên ${data.summary?.ready_pairs || 0}/${data.summary?.total_ground_truths || 0} cặp Ground Truth!`,
        'success'
      );
    } catch (err) {
      showNotification(`Lỗi chạy đánh giá Ground Truths: ${err.response?.data?.detail || err.message}`, 'error');
    } finally {
      setEvaluating(false);
    }
  };

  const handleAlgorithmChange = async (newAlgo) => {
    setSelectedAlgorithm(newAlgo);
    if (showEvalPanel) {
      handleRunEvaluation(newAlgo, selectedCombo, selectedSplit);
    }
    if (openMatchesPostId) {
      try {
        const matchData = await getPostMatches(openMatchesPostId, 0.3, 10, newAlgo);
        const list = matchData.items || matchData.matches || [];
        setPostMatchesMap((prev) => ({ ...prev, [openMatchesPostId]: list }));
      } catch (err) {
        console.error(err);
      }
    }
  };

  const handleComboChange = async (newCombo) => {
    setSelectedCombo(newCombo);
    if (showEvalPanel) {
      handleRunEvaluation(selectedAlgorithm, newCombo, selectedSplit);
    }
  };

  const handleSplitChange = async (newSplit) => {
    setSelectedSplit(newSplit);
    handleRunEvaluation(selectedAlgorithm, selectedCombo, newSplit);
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

  useEffect(() => {
    evaluateGroundTruths(selectedAlgorithm)
      .then((data) => {
        setEvalData(data);
        setShowEvalPanel(true);
      })
      .catch(() => null);
  }, []);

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
      const res = await triggerMatchingBackfill(200, 10, 0.3, selectedAlgorithm);
      showNotification(
        `🔗 Đã ghép cặp lại ${res.posts_processed} bài đăng (${selectedAlgorithm} — Tạo mới: ${res.matches_created}, Cập nhật: ${res.matches_updated})!`,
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
      await triggerPostMatching(postId, 10, 0.3, selectedAlgorithm);
      const matchData = await getPostMatches(postId, 0.3, 10, selectedAlgorithm);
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
      const matchData = await getPostMatches(postId, 0.3, 10, selectedAlgorithm);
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

          <select
            value={selectedAlgorithm}
            onChange={(e) => handleAlgorithmChange(e.target.value)}
            className="px-3 py-2 text-xs sm:text-sm border-2 border-emerald-300 rounded-xl bg-emerald-50/60 text-emerald-950 font-bold focus:outline-none focus:ring-2 focus:ring-emerald-400"
            title="Chọn 1 trong 5 thuật toán ghép đa ảnh (Nhóm A) ngay sau bước CLIP Embedding + L2"
          >
            {GROUP_A_ALGORITHMS.map((algo) => (
              <option key={algo.key} value={algo.key}>
                🧪 Thuật toán: {algo.fullName}
              </option>
            ))}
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
            title="Tính toán và cập nhật lại toàn bộ các cặp ghép đôi Mất - Nhặt bằng thuật toán Nhóm A đang chọn"
          >
            <GitCompare size={15} className={matchingBackfilling ? 'animate-spin' : ''} />
            {matchingBackfilling ? 'Đang ghép cặp...' : '🔗 Ghép Cặp Lại Toàn Kho Bài'}
          </button>

          <button
            onClick={() => handleRunEvaluation(selectedAlgorithm)}
            disabled={evaluating}
            className="flex items-center gap-1.5 px-3.5 py-2 bg-gradient-to-r from-amber-500 to-orange-600 hover:from-amber-600 hover:to-orange-700 text-white text-xs sm:text-sm font-extrabold rounded-xl shadow-xs transition-all active:scale-95 disabled:opacity-50"
            title="Chấm điểm độ chính xác 5 thuật toán (Nhóm A) × 8 tổ hợp (Nhóm B) trên 37 cặp đáp án chuẩn (Hit@1, MRR, NDCG)"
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

      {/* BẢNG BÁO CÁO ĐÁNH GIÁ NHÓM A (5 THUẬT TOÁN) × NHÓM B (8 TỔ HỢP TÍN HIỆU) TRÊN BẢNG GROUND_TRUTHS */}
      {showEvalPanel && evalData && (() => {
        const groupBMap = evalData.group_b_by_algorithm || {};
        const groupBRows = groupBMap[selectedAlgorithm] || evalData.group_b_study || [];
        const activeComboRow =
          groupBRows.find((r) => r.combo_key === selectedCombo) || groupBRows[groupBRows.length - 1];

        const activeMetrics = activeComboRow
          ? evalDirection === 'lost_to_found'
            ? activeComboRow.lost_to_found
            : evalDirection === 'found_to_lost'
            ? activeComboRow.found_to_lost
            : activeComboRow.bidirectional
          : evalDirection === 'lost_to_found'
          ? evalData.metrics_lost_to_found
          : evalDirection === 'found_to_lost'
          ? evalData.metrics_found_to_lost
          : evalData.metrics_bidirectional;

        const rowsA = evalData.ablation_study || [];
        const maxHit1A = Math.max(...rowsA.map((r) => (r[evalDirection] || r.lost_to_found)?.hit_at_1 || 0));
        const maxHit3A = Math.max(...rowsA.map((r) => (r[evalDirection] || r.lost_to_found)?.hit_at_3 || 0));
        const maxMrrA = Math.max(...rowsA.map((r) => (r[evalDirection] || r.lost_to_found)?.mrr || 0));
        const maxNdcg5A = Math.max(...rowsA.map((r) => (r[evalDirection] || r.lost_to_found)?.ndcg_at_5 || 0));
        const maxGapA = Math.max(...rowsA.map((r) => (r[evalDirection] || r.lost_to_found)?.score_gap || 0));

        const maxHit1B = Math.max(...groupBRows.map((r) => (r[evalDirection] || r.lost_to_found)?.hit_at_1 || 0));
        const maxHit3B = Math.max(...groupBRows.map((r) => (r[evalDirection] || r.lost_to_found)?.hit_at_3 || 0));
        const maxMrrB = Math.max(...groupBRows.map((r) => (r[evalDirection] || r.lost_to_found)?.mrr || 0));
        const maxNdcg5B = Math.max(...groupBRows.map((r) => (r[evalDirection] || r.lost_to_found)?.ndcg_at_5 || 0));
        const maxGapB = Math.max(...groupBRows.map((r) => (r[evalDirection] || r.lost_to_found)?.score_gap || 0));

        const allPairs = evalData.pair_details || [];
        const getPairRanksForActiveSelection = (item) => {
          const rMat = item.ranks_matrix?.[selectedAlgorithm]?.[selectedCombo];
          if (rMat) {
            return { r1: rMat.lost_to_found, r2: rMat.found_to_lost };
          }
          return { r1: item.rank_lost_to_found, r2: item.rank_found_to_lost };
        };

        const countTop1 = allPairs.filter((item) => {
          const { r1, r2 } = getPairRanksForActiveSelection(item);
          if (evalDirection === 'lost_to_found') return r1 === 1;
          if (evalDirection === 'found_to_lost') return r2 === 1;
          return r1 === 1 && r2 === 1;
        }).length;

        const countNotTop1 = allPairs.length - countTop1;

        const countDiffAlgos = allPairs.filter((item) => {
          if (detailViewMode === 'group_b') {
            const rCombos = item.ranks_matrix?.[selectedAlgorithm] || item.ranks_by_combo || {};
            const l2fSet = new Set(Object.values(rCombos).map((v) => v?.lost_to_found));
            const f2lSet = new Set(Object.values(rCombos).map((v) => v?.found_to_lost));
            if (evalDirection === 'lost_to_found') return l2fSet.size > 1;
            if (evalDirection === 'found_to_lost') return f2lSet.size > 1;
            return l2fSet.size > 1 || f2lSet.size > 1;
          }
          const rba = item.ranks_by_algo || {};
          const l2fSet = new Set(Object.values(rba).map((v) => v?.lost_to_found));
          const f2lSet = new Set(Object.values(rba).map((v) => v?.found_to_lost));
          if (evalDirection === 'lost_to_found') return l2fSet.size > 1;
          if (evalDirection === 'found_to_lost') return f2lSet.size > 1;
          return l2fSet.size > 1 || f2lSet.size > 1;
        }).length;

        const filteredPairs = allPairs.filter((item) => {
          const { r1, r2 } = getPairRanksForActiveSelection(item);
          if (pairFilter === 'top1') {
            if (evalDirection === 'lost_to_found') return r1 === 1;
            if (evalDirection === 'found_to_lost') return r2 === 1;
            return r1 === 1 && r2 === 1;
          }
          if (pairFilter === 'not_top1') {
            if (evalDirection === 'lost_to_found') return r1 !== 1;
            if (evalDirection === 'found_to_lost') return r2 !== 1;
            return r1 !== 1 || r2 !== 1;
          }
          if (pairFilter === 'diff') {
            if (detailViewMode === 'group_b') {
              const rCombos = item.ranks_matrix?.[selectedAlgorithm] || item.ranks_by_combo || {};
              const l2fSet = new Set(Object.values(rCombos).map((v) => v?.lost_to_found));
              const f2lSet = new Set(Object.values(rCombos).map((v) => v?.found_to_lost));
              if (evalDirection === 'lost_to_found') return l2fSet.size > 1;
              if (evalDirection === 'found_to_lost') return f2lSet.size > 1;
              return l2fSet.size > 1 || f2lSet.size > 1;
            }
            const rba = item.ranks_by_algo || {};
            const l2fSet = new Set(Object.values(rba).map((v) => v?.lost_to_found));
            const f2lSet = new Set(Object.values(rba).map((v) => v?.found_to_lost));
            if (evalDirection === 'lost_to_found') return l2fSet.size > 1;
            if (evalDirection === 'found_to_lost') return f2lSet.size > 1;
            return l2fSet.size > 1 || f2lSet.size > 1;
          }
          return true;
        });

        const activeAlgoLabel =
          GROUP_A_ALGORITHMS.find((a) => a.key === selectedAlgorithm)?.fullName || selectedAlgorithm;
        const activeComboLabel =
          GROUP_B_COMBINATIONS.find((c) => c.key === selectedCombo)?.fullName || selectedCombo;

        return (
          <div className="bg-white rounded-2xl border-2 border-amber-300 shadow-lg overflow-hidden">
            {/* Header */}
            <div className="bg-gradient-to-r from-amber-500 via-orange-500 to-orange-600 px-5 py-4 text-white flex flex-col lg:flex-row lg:items-center justify-between gap-3">
              <div>
                <h3 className="text-base sm:text-lg font-black uppercase tracking-wide flex items-center gap-2">
                  📊 Thực Nghiệm Nhóm A (5 Thuật Toán Đa Ảnh) × Nhóm B (8 Tổ Hợp Tín Hiệu Ghép Cặp)
                </h3>
                <div className="flex flex-wrap items-center gap-2 text-xs text-amber-50 mt-1">
                  <span className="bg-black/20 px-2.5 py-0.5 rounded-full font-bold">
                    ✅ Ground Truth: {evalData.summary?.ready_pairs}/{evalData.summary?.total_ground_truths} cặp chuẩn (100%)
                  </span>
                  <span className="bg-black/20 px-2.5 py-0.5 rounded-full font-bold">
                    🗂️ Tập Ứng Viên: {evalData.summary?.candidate_lost_posts_pool} Bài Mất (Lost) × {evalData.summary?.candidate_found_posts_pool} Bài Nhặt (Found) = {(evalData.summary?.candidate_lost_posts_pool || 56) + (evalData.summary?.candidate_found_posts_pool || 65)} bài
                  </span>
                  <span className="bg-black/25 px-2.5 py-0.5 rounded-full font-bold">
                    ⚙️ Đang xem: {GROUP_A_ALGORITHMS.find((a) => a.key === selectedAlgorithm)?.shortName} × {GROUP_B_COMBINATIONS.find((c) => c.key === selectedCombo)?.shortName}
                  </span>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  onClick={() => setShowFullMatrix(!showFullMatrix)}
                  className={`px-3 py-1.5 text-xs font-extrabold rounded-xl flex items-center gap-1.5 transition-all ${
                    showFullMatrix
                      ? 'bg-indigo-900 text-white shadow-sm'
                      : 'bg-white text-amber-900 hover:bg-amber-50'
                  }`}
                >
                  {showFullMatrix ? 'Ẩn Ma Trận 5×8 (40 Cấu Hình)' : '📐 Xem Đủ Ma Trận 5×8 (40 Cấu Hình)'}
                </button>
                <button
                  onClick={() => handleRunEvaluation(selectedAlgorithm, selectedCombo)}
                  disabled={evaluating}
                  className="px-3 py-1.5 bg-white/20 hover:bg-white/30 text-white text-xs font-bold rounded-xl flex items-center gap-1.5 transition-all"
                >
                  <RefreshCw size={13} className={evaluating ? 'animate-spin' : ''} />
                  Tính lại
                </button>
                <button
                  onClick={() => setShowEvalPanel(false)}
                  className="px-3 py-1.5 bg-black/25 hover:bg-black/35 text-white text-xs font-bold rounded-xl flex items-center gap-1"
                >
                  <X size={14} /> Thu gọn
                </button>
              </div>
            </div>

            {/* Thanh chọn Tập Đánh Giá (Validation / Hold-out Test Split — Zero Test-Set Leakage) */}
            <div className="bg-indigo-50/80 px-5 py-3 border-b border-indigo-200 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
              <div className="flex flex-col">
                <span className="text-xs font-extrabold text-indigo-950 uppercase tracking-wide">
                  🧪 Phân tách dữ liệu Validation / Hold-out Test (Zero Test-Set Leakage):
                </span>
                <span className="text-[11px] text-indigo-700 font-semibold">
                  {evalData.summary?.split_name || 'Toàn bộ 68 cặp chuẩn'} • Giao thoa Bể Cô Lập (Val ∩ Test): {evalData.summary?.disjoint_pool_overlap ?? 0} bài
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {EVALUATION_SPLITS.map((sp) => (
                  <button
                    key={sp.key}
                    onClick={() => handleSplitChange(sp.key)}
                    title={sp.desc}
                    className={`px-3 py-1.5 rounded-xl text-xs font-extrabold transition-all ${
                      selectedSplit === sp.key
                        ? 'bg-indigo-700 text-white shadow-sm'
                        : 'bg-white text-gray-700 border border-indigo-200 hover:bg-indigo-50'
                    }`}
                  >
                    {sp.shortName}
                  </button>
                ))}
              </div>
            </div>

            {/* Thanh chọn Chiều Đánh Giá (3 Tabs trực quan dễ nhìn) */}
            <div className="bg-amber-50/70 px-5 py-3 border-b border-amber-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <span className="text-xs font-extrabold text-amber-950 uppercase tracking-wide">
                🧭 Chọn chiều truy vấn đánh giá:
              </span>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  onClick={() => setEvalDirection('lost_to_found')}
                  className={`px-3.5 py-1.5 rounded-xl text-xs font-extrabold transition-all ${
                    evalDirection === 'lost_to_found'
                      ? 'bg-amber-600 text-white shadow-sm'
                      : 'bg-white text-gray-700 border border-gray-200 hover:bg-gray-50'
                  }`}
                >
                  ➡️ Chiều Thuận: Lost → Found ({evalData.summary?.ready_pairs || 37} truy vấn)
                </button>
                <button
                  onClick={() => setEvalDirection('found_to_lost')}
                  className={`px-3.5 py-1.5 rounded-xl text-xs font-extrabold transition-all ${
                    evalDirection === 'found_to_lost'
                      ? 'bg-amber-600 text-white shadow-sm'
                      : 'bg-white text-gray-700 border border-gray-200 hover:bg-gray-50'
                  }`}
                >
                  ⬅️ Chiều Ngược: Found → Lost ({evalData.summary?.ready_pairs || 37} truy vấn)
                </button>
                <button
                  onClick={() => setEvalDirection('bidirectional')}
                  className={`px-3.5 py-1.5 rounded-xl text-xs font-extrabold transition-all ${
                    evalDirection === 'bidirectional'
                      ? 'bg-amber-600 text-white shadow-sm'
                      : 'bg-white text-gray-700 border border-gray-200 hover:bg-gray-50'
                  }`}
                >
                  🔄 Trung Bình Cả 2 Chiều ({(evalData.summary?.ready_pairs || 37) * 2} truy vấn)
                </button>
              </div>
            </div>

            <div className="p-5 space-y-6">
              {/* 1. Bộ 6 Thẻ Chỉ Số Cốt Lõi Của Cấu Hình Đang Chọn (Thuật Toán Nhóm A + Tổ Hợp Nhóm B) */}
              {activeMetrics && (
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span className="font-extrabold text-gray-800 uppercase">
                      📌 Chỉ số của cấu hình đang chọn:{' '}
                      <span className="text-emerald-700">{activeAlgoLabel}</span>
                      {' × '}
                      <span className="text-indigo-700">{activeComboLabel}</span>
                    </span>
                  </div>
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
                        Top-5: {activeMetrics.count_at_5}/{activeMetrics.total_queries} • Top-10: {activeMetrics.count_at_10}/{activeMetrics.total_queries}
                      </p>
                    </div>

                    <div className="bg-purple-50 border border-purple-200 p-3.5 rounded-xl">
                      <p className="text-[10px] font-extrabold text-purple-800 uppercase">MRR (Mean Reciprocal Rank)</p>
                      <p className="text-2xl font-black text-purple-700 mt-1">{formatScoreRaw(activeMetrics.mrr)}</p>
                      <p className="text-[11px] font-semibold text-purple-700 mt-0.5">
                        Tương đương: {formatPercent(activeMetrics.mrr)}
                      </p>
                    </div>

                    <div className="bg-blue-50 border border-blue-200 p-3.5 rounded-xl">
                      <p className="text-[10px] font-extrabold text-blue-800 uppercase">NDCG@5 / NDCG@10</p>
                      <p className="text-xl font-black text-blue-700 mt-1">
                        {formatScoreRaw(activeMetrics.ndcg_at_5)} <span className="text-xs font-bold text-gray-400">/</span> {formatScoreRaw(activeMetrics.ndcg_at_10)}
                      </p>
                      <p className="text-[11px] font-semibold text-blue-700 mt-0.5">
                        Chất lượng xếp hạng Top-K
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
                </div>
              )}

              {/* 2. Bảng So Sánh 5 Thuật Toán Ghép Đa Ảnh (Nhóm A — Thuần Vector L2 CLIP Image Only) */}
              {evalData.ablation_study && (
                <div className="space-y-2">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <h4 className="text-xs sm:text-sm font-black text-gray-900 uppercase">
                      🔬 Bảng 1 (Nhóm A) — Đối Sánh 5 Thuật Toán Ghép Đa Ảnh (Thuần Vector L2 CLIP — Image Only)
                    </h4>
                    <span className="text-[11px] text-gray-500 font-semibold">
                      💡 Bấm vào dòng bất kỳ để chọn thuật toán hình ảnh cho Bảng Nhóm B bên dưới
                    </span>
                  </div>
                  <div className="overflow-x-auto rounded-xl border border-gray-200 shadow-xs">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead>
                        <tr className="bg-gray-100 text-gray-700 font-extrabold uppercase text-[11px]">
                          <th className="py-3 px-3 border-b">Thuật toán ghép đa ảnh (Nhóm A)</th>
                          <th className="py-3 px-2.5 border-b text-center">Top-1 Acc (Hit@1)</th>
                          <th className="py-3 px-2.5 border-b text-center">Top-3 Acc (Hit@3)</th>
                          <th className="py-3 px-2.5 border-b text-center">Top-5 Acc</th>
                          <th className="py-3 px-2.5 border-b text-center">Top-10 Acc</th>
                          <th className="py-3 px-2.5 border-b text-center">MRR</th>
                          <th className="py-3 px-2.5 border-b text-center">NDCG@5</th>
                          <th className="py-3 px-2.5 border-b text-center">TB Cặp Đúng</th>
                          <th className="py-3 px-2.5 border-b text-center">TB Bài Sai #1</th>
                          <th className="py-3 px-2.5 border-b text-center">Score Gap (Δ)</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-gray-100">
                        {evalData.ablation_study.map((row) => {
                          const m = row[evalDirection] || row.lost_to_found;
                          const isSelected = row.config_key === selectedAlgorithm;
                          const isTopHit1 = m.hit_at_1 === maxHit1A && maxHit1A > 0;
                          const isTopHit3 = m.hit_at_3 === maxHit3A && maxHit3A > 0;
                          const isTopMrr = m.mrr === maxMrrA && maxMrrA > 0;
                          const isTopNdcg5 = m.ndcg_at_5 === maxNdcg5A && maxNdcg5A > 0;
                          const isTopGap = m.score_gap === maxGapA && maxGapA > 0;

                          return (
                            <tr
                              key={row.config_key}
                              onClick={() => handleAlgorithmChange(row.config_key)}
                              className={`cursor-pointer transition-colors ${
                                isSelected
                                  ? 'bg-emerald-50/90 font-bold text-emerald-950 ring-1 ring-inset ring-emerald-400'
                                  : 'hover:bg-gray-50'
                              }`}
                            >
                              <td className="py-3 px-3 font-bold">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span>{row.config_name}</span>
                                  {isSelected && (
                                    <span className="px-2 py-0.5 text-[10px] bg-emerald-600 text-white rounded-full font-extrabold">
                                      Đang chọn
                                    </span>
                                  )}
                                  {isTopHit1 && (
                                    <span className="px-2 py-0.5 text-[10px] bg-amber-100 text-amber-800 border border-amber-300 rounded-full font-extrabold">
                                      🏆 Top-1 cao nhất
                                    </span>
                                  )}
                                </div>
                              </td>
                              <td className={`py-3 px-2.5 text-center font-extrabold ${isTopHit1 ? 'text-emerald-700 bg-emerald-50/60' : 'text-gray-800'}`}>
                                <div>{formatPercent(m.hit_at_1)}</div>
                                <div className="text-[10px] text-gray-500 font-semibold">({m.count_at_1}/{m.total_queries})</div>
                              </td>
                              <td className={`py-3 px-2.5 text-center ${isTopHit3 ? 'font-extrabold text-teal-700' : ''}`}>
                                <div>{formatPercent(m.hit_at_3)}</div>
                                <div className="text-[10px] text-gray-500 font-semibold">({m.count_at_3}/{m.total_queries})</div>
                              </td>
                              <td className="py-3 px-2.5 text-center">
                                <div>{formatPercent(m.hit_at_5)}</div>
                                <div className="text-[10px] text-gray-400">({m.count_at_5}/{m.total_queries})</div>
                              </td>
                              <td className="py-3 px-2.5 text-center">
                                <div>{formatPercent(m.hit_at_10)}</div>
                                <div className="text-[10px] text-gray-400">({m.count_at_10}/{m.total_queries})</div>
                              </td>
                              <td className={`py-3 px-2.5 text-center font-mono ${isTopMrr ? 'font-extrabold text-purple-700 bg-purple-50/50' : ''}`}>
                                {formatScoreRaw(m.mrr)}
                              </td>
                              <td className={`py-3 px-2.5 text-center font-mono ${isTopNdcg5 ? 'font-extrabold text-blue-700 bg-blue-50/50' : ''}`}>
                                {formatScoreRaw(m.ndcg_at_5)}
                              </td>
                              <td className="py-3 px-2.5 text-center font-mono text-emerald-700 font-semibold">
                                {formatPercent(m.mean_positive_score)}
                              </td>
                              <td className="py-3 px-2.5 text-center font-mono text-rose-600 font-semibold">
                                {formatPercent(m.mean_hard_negative_score)}
                              </td>
                              <td className={`py-3 px-2.5 text-center font-mono ${isTopGap ? 'font-extrabold text-amber-700 bg-amber-50/60' : 'text-amber-700 font-bold'}`}>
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

              {/* 2B. BẢNG THỰC NGHIỆM NHÓM B — 8 TỔ HỢP TÍN HIỆU GHÉP CẶP (IMAGE, CATEGORY, LOCATION, TIME) */}
              {groupBRows.length > 0 && (
                <div className="space-y-3 bg-indigo-50/35 p-4 rounded-2xl border-2 border-indigo-200">
                  <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-2.5">
                    <div>
                      <h4 className="text-xs sm:text-sm font-black text-indigo-950 uppercase flex items-center gap-2">
                        🧪 Bảng 2 (Nhóm B) — 8 Tổ Hợp Tín Hiệu Ghép Cặp (Từ Image Only Đến Full Model)
                      </h4>
                      <p className="text-[11px] text-indigo-900/80 font-medium mt-0.5">
                        Giữ cố định thuật toán ảnh: <strong>{activeAlgoLabel}</strong> • Trọng số chuẩn: Image (0.55) + Category (0.25) + Location (0.12) + Time (0.08) + Semantic Gate (×0.35 khi lệch nhóm vật thể)
                      </p>
                    </div>

                    {/* Các nút chuyển nhanh giữa 5 thuật toán Nhóm A */}
                    <div className="flex flex-wrap items-center gap-1.5">
                      {GROUP_A_ALGORITHMS.map((algo) => (
                        <button
                          key={algo.key}
                          onClick={() => handleAlgorithmChange(algo.key)}
                          className={`px-2.5 py-1 rounded-lg text-[11px] font-extrabold transition-all ${
                            selectedAlgorithm === algo.key
                              ? 'bg-indigo-700 text-white shadow-xs'
                              : 'bg-white text-indigo-900 border border-indigo-200 hover:bg-indigo-100'
                          }`}
                        >
                          {algo.shortName}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="overflow-x-auto rounded-xl border border-indigo-200 bg-white shadow-xs">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead>
                        <tr className="bg-indigo-900 text-white font-extrabold uppercase text-[11px]">
                          <th className="py-3 px-3 border-b border-indigo-800">
                            8 Tổ hợp tín hiệu ghép cặp (Nhóm B — {GROUP_A_ALGORITHMS.find((a) => a.key === selectedAlgorithm)?.shortName})
                          </th>
                          <th className="py-3 px-2.5 border-b border-indigo-800 text-center">Top-1 Acc (Hit@1)</th>
                          <th className="py-3 px-2.5 border-b border-indigo-800 text-center">Δ so với Image Only</th>
                          <th className="py-3 px-2.5 border-b border-indigo-800 text-center">Top-3 Acc (Hit@3)</th>
                          <th className="py-3 px-2.5 border-b border-indigo-800 text-center">Top-5 Acc</th>
                          <th className="py-3 px-2.5 border-b border-indigo-800 text-center">Top-10 Acc</th>
                          <th className="py-3 px-2.5 border-b border-indigo-800 text-center">MRR</th>
                          <th className="py-3 px-2.5 border-b border-indigo-800 text-center">NDCG@5</th>
                          <th className="py-3 px-2.5 border-b border-indigo-800 text-center">TB Cặp Đúng</th>
                          <th className="py-3 px-2.5 border-b border-indigo-800 text-center">TB Bài Sai #1</th>
                          <th className="py-3 px-2.5 border-b border-indigo-800 text-center">Score Gap (Δ)</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-gray-100">
                        {groupBRows.map((row) => {
                          const m = row[evalDirection] || row.lost_to_found;
                          const baseImgOnly = (groupBRows[0]?.[evalDirection] || groupBRows[0]?.lost_to_found)?.hit_at_1 || 0;
                          const deltaHit1 = m.hit_at_1 - baseImgOnly;
                          const isSelected = row.combo_key === selectedCombo;
                          const isTopHit1 = m.hit_at_1 === maxHit1B && maxHit1B > 0;
                          const isTopHit3 = m.hit_at_3 === maxHit3B && maxHit3B > 0;
                          const isTopMrr = m.mrr === maxMrrB && maxMrrB > 0;
                          const isTopNdcg5 = m.ndcg_at_5 === maxNdcg5B && maxNdcg5B > 0;
                          const isTopGap = m.score_gap === maxGapB && maxGapB > 0;

                          return (
                            <tr
                              key={row.combo_key}
                              onClick={() => handleComboChange(row.combo_key)}
                              className={`cursor-pointer transition-colors ${
                                isSelected
                                  ? 'bg-indigo-50/90 font-bold text-indigo-950 ring-1 ring-inset ring-indigo-400'
                                  : 'hover:bg-gray-50'
                              }`}
                            >
                              <td className="py-3 px-3 font-bold">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span>{row.combo_name}</span>
                                  {isSelected && (
                                    <span className="px-2 py-0.5 text-[10px] bg-indigo-600 text-white rounded-full font-extrabold">
                                      Đang chọn
                                    </span>
                                  )}
                                  {isTopHit1 && (
                                    <span className="px-2 py-0.5 text-[10px] bg-amber-100 text-amber-800 border border-amber-300 rounded-full font-extrabold">
                                      🏆 Đỉnh Nhóm B
                                    </span>
                                  )}
                                </div>
                              </td>
                              <td className={`py-3 px-2.5 text-center font-extrabold ${isTopHit1 ? 'text-emerald-700 bg-emerald-50/60' : 'text-gray-800'}`}>
                                <div>{formatPercent(m.hit_at_1)}</div>
                                <div className="text-[10px] text-gray-500 font-semibold">({m.count_at_1}/{m.total_queries})</div>
                              </td>
                              <td className="py-3 px-2.5 text-center font-mono font-bold">
                                {row.combo_key === 'img_only' ? (
                                  <span className="text-gray-400">Baseline</span>
                                ) : deltaHit1 > 0 ? (
                                  <span className="text-emerald-700 bg-emerald-50 px-1.5 py-0.5 rounded border border-emerald-200">
                                    +{ (deltaHit1 * 100).toFixed(1) }%
                                  </span>
                                ) : deltaHit1 < 0 ? (
                                  <span className="text-rose-600 bg-rose-50 px-1.5 py-0.5 rounded border border-rose-200">
                                    { (deltaHit1 * 100).toFixed(1) }%
                                  </span>
                                ) : (
                                  <span className="text-gray-500">0.0%</span>
                                )}
                              </td>
                              <td className={`py-3 px-2.5 text-center ${isTopHit3 ? 'font-extrabold text-teal-700' : ''}`}>
                                <div>{formatPercent(m.hit_at_3)}</div>
                                <div className="text-[10px] text-gray-500 font-semibold">({m.count_at_3}/{m.total_queries})</div>
                              </td>
                              <td className="py-3 px-2.5 text-center">
                                <div>{formatPercent(m.hit_at_5)}</div>
                                <div className="text-[10px] text-gray-400">({m.count_at_5}/{m.total_queries})</div>
                              </td>
                              <td className="py-3 px-2.5 text-center">
                                <div>{formatPercent(m.hit_at_10)}</div>
                                <div className="text-[10px] text-gray-400">({m.count_at_10}/{m.total_queries})</div>
                              </td>
                              <td className={`py-3 px-2.5 text-center font-mono ${isTopMrr ? 'font-extrabold text-purple-700 bg-purple-50/50' : ''}`}>
                                {formatScoreRaw(m.mrr)}
                              </td>
                              <td className={`py-3 px-2.5 text-center font-mono ${isTopNdcg5 ? 'font-extrabold text-blue-700 bg-blue-50/50' : ''}`}>
                                {formatScoreRaw(m.ndcg_at_5)}
                              </td>
                              <td className="py-3 px-2.5 text-center font-mono text-emerald-700 font-semibold">
                                {formatPercent(m.mean_positive_score)}
                              </td>
                              <td className="py-3 px-2.5 text-center font-mono text-rose-600 font-semibold">
                                {formatPercent(m.mean_hard_negative_score)}
                              </td>
                              <td className={`py-3 px-2.5 text-center font-mono ${isTopGap ? 'font-extrabold text-amber-700 bg-amber-50/60' : 'text-amber-700 font-bold'}`}>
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

              {/* 2C. MA TRẬN TỔNG HỢP 5 THUẬT TOÁN (NHÓM A) × 8 TỔ HỢP TÍN HIỆU (NHÓM B) = 40 CẤU HÌNH */}
              {showFullMatrix && evalData.group_b_by_algorithm && (
                <div className="space-y-3 bg-slate-50 p-4 rounded-2xl border-2 border-slate-300">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <div>
                      <h4 className="text-xs sm:text-sm font-black text-slate-900 uppercase">
                        📐 Bảng Ma Trận Tổng Hợp: 5 Thuật Toán (Nhóm A) × 8 Tổ Hợp (Nhóm B) = 40 Cấu Hình Thực Nghiệm
                      </h4>
                      <p className="text-[11px] text-slate-600 font-medium">
                        Hiển thị <strong>Hit@1 (Top-1)</strong> • <strong>Hit@3 (Top-3)</strong> • <strong>MRR</strong> theo chiều đang chọn ({evalDirection === 'lost_to_found' ? 'Lost → Found' : evalDirection === 'found_to_lost' ? 'Found → Lost' : 'Trung bình 2 chiều'})
                      </p>
                    </div>
                  </div>
                  <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-xs">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead>
                        <tr className="bg-slate-800 text-white font-extrabold uppercase text-[10px]">
                          <th className="py-2.5 px-3 border-b border-slate-700">Tổ hợp tín hiệu (Nhóm B) \ Thuật toán (Nhóm A)</th>
                          {GROUP_A_ALGORITHMS.map((algo) => (
                            <th key={algo.key} className="py-2.5 px-2.5 border-b border-slate-700 text-center">
                              {algo.shortName}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-gray-100">
                        {GROUP_B_COMBINATIONS.map((combo) => (
                          <tr key={combo.key} className="hover:bg-slate-50">
                            <td className="py-2.5 px-3 font-extrabold text-slate-900">
                              {combo.fullName}
                            </td>
                            {GROUP_A_ALGORITHMS.map((algo) => {
                              const rowB = (evalData.group_b_by_algorithm?.[algo.key] || []).find(
                                (r) => r.combo_key === combo.key
                              );
                              const m = rowB ? rowB[evalDirection] || rowB.lost_to_found : null;
                              const isActiveCell =
                                algo.key === selectedAlgorithm && combo.key === selectedCombo;
                              return (
                                <td
                                  key={algo.key}
                                  onClick={() => {
                                    setSelectedAlgorithm(algo.key);
                                    setSelectedCombo(combo.key);
                                    handleRunEvaluation(algo.key, combo.key);
                                  }}
                                  className={`py-2.5 px-2.5 text-center cursor-pointer transition-all ${
                                    isActiveCell
                                      ? 'bg-emerald-100 ring-2 ring-inset ring-emerald-600 font-black'
                                      : 'hover:bg-indigo-50/60'
                                  }`}
                                >
                                  {m ? (
                                    <div className="space-y-0.5">
                                      <div className="text-xs font-extrabold text-emerald-700">
                                        Hit@1: {formatPercent(m.hit_at_1)} ({m.count_at_1}/{m.total_queries})
                                      </div>
                                      <div className="text-[10px] font-semibold text-teal-700">
                                        Hit@3: {formatPercent(m.hit_at_3)} • MRR: {formatScoreRaw(m.mrr)}
                                      </div>
                                    </div>
                                  ) : (
                                    '-'
                                  )}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* 3. Bảng Truy Vết Chi Tiết Từng Cặp Trong ground_truths */}
              {evalData.pair_details && (
                <div className="space-y-3">
                  <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <h4 className="text-xs sm:text-sm font-black text-gray-900 uppercase">
                        📋 Bảng 3 — Chi Tiết Điểm & Hạng ({evalDirection === 'lost_to_found' ? 'Chiều L→F' : evalDirection === 'found_to_lost' ? 'Chiều F→L' : 'Cả 2 Chiều L→F & F→L'}) Trên {allPairs.length} Cặp Ground Truth
                      </h4>
                      <div className="inline-flex rounded-lg border border-gray-200 bg-gray-100 p-0.5">
                        <button
                          onClick={() => setDetailViewMode('group_b')}
                          className={`px-2.5 py-1 rounded-md text-[11px] font-extrabold transition-all ${
                            detailViewMode === 'group_b'
                              ? 'bg-indigo-600 text-white shadow-2xs'
                              : 'text-gray-700 hover:text-gray-900'
                          }`}
                        >
                          Xem 8 Tổ Hợp Nhóm B ({GROUP_A_ALGORITHMS.find((a) => a.key === selectedAlgorithm)?.shortName})
                        </button>
                        <button
                          onClick={() => setDetailViewMode('group_a')}
                          className={`px-2.5 py-1 rounded-md text-[11px] font-extrabold transition-all ${
                            detailViewMode === 'group_a'
                              ? 'bg-emerald-600 text-white shadow-2xs'
                              : 'text-gray-700 hover:text-gray-900'
                          }`}
                        >
                          Xem 5 Thuật Toán Nhóm A (Image Only)
                        </button>
                      </div>
                    </div>

                    {/* Bộ lọc nhanh các cặp Ground Truth */}
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        onClick={() => setPairFilter('all')}
                        className={`px-2.5 py-1 rounded-lg text-[11px] font-bold transition-all ${
                          pairFilter === 'all'
                            ? 'bg-gray-900 text-white'
                            : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
                        }`}
                      >
                        Tất cả ({allPairs.length})
                      </button>
                      <button
                        onClick={() => setPairFilter('top1')}
                        className={`px-2.5 py-1 rounded-lg text-[11px] font-bold transition-all ${
                          pairFilter === 'top1'
                            ? 'bg-emerald-600 text-white'
                            : 'bg-emerald-50 text-emerald-800 border border-emerald-200 hover:bg-emerald-100'
                        }`}
                      >
                        ✅ Đứng #1 ({countTop1})
                      </button>
                      <button
                        onClick={() => setPairFilter('not_top1')}
                        className={`px-2.5 py-1 rounded-lg text-[11px] font-bold transition-all ${
                          pairFilter === 'not_top1'
                            ? 'bg-amber-600 text-white'
                            : 'bg-amber-50 text-amber-800 border border-amber-200 hover:bg-amber-100'
                        }`}
                      >
                        ⚠️ Chưa đứng #1 ({countNotTop1})
                      </button>
                      <button
                        onClick={() => setPairFilter('diff')}
                        className={`px-2.5 py-1 rounded-lg text-[11px] font-bold transition-all ${
                          pairFilter === 'diff'
                            ? 'bg-indigo-600 text-white'
                            : 'bg-indigo-50 text-indigo-800 border border-indigo-200 hover:bg-indigo-100'
                        }`}
                      >
                        🔀 Khác hạng ({countDiffAlgos})
                      </button>
                    </div>
                  </div>

                  <div className="overflow-x-auto max-h-[560px] overflow-y-auto rounded-xl border border-gray-200 shadow-xs">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead className="sticky top-0 bg-gray-100 text-gray-700 font-extrabold uppercase text-[10px] z-10 shadow-2xs">
                        <tr>
                          <th className="py-2.5 px-2 border-b text-center">#</th>
                          <th className="py-2.5 px-3 border-b">Bài Báo Mất (Lost)</th>
                          <th className="py-2.5 px-3 border-b">Bài Nhặt Được Chuẩn (Found)</th>
                          <th className="py-2.5 px-2 border-b text-center">Tín Hiệu Metadata</th>
                          {detailViewMode === 'group_b' ? (
                            GROUP_B_COMBINATIONS.map((c) => (
                              <th key={c.key} className="py-2.5 px-2 border-b text-center">
                                {c.shortName}
                              </th>
                            ))
                          ) : (
                            GROUP_A_ALGORITHMS.map((a) => (
                              <th key={a.key} className="py-2.5 px-2.5 border-b text-center">
                                {a.shortName}
                              </th>
                            ))
                          )}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-gray-100">
                        {filteredPairs.map((item, idx) => {
                          const s = item.scores || {};
                          const algoScores = s.algo_scores || {};
                          const ranksByAlgo = item.ranks_by_algo || {};
                          const { r1, r2 } = getPairRanksForActiveSelection(item);

                          const renderRankBadge = (rk, prefix = '') => {
                            if (rk === 1) {
                              return (
                                <span className="px-2 py-0.5 bg-emerald-600 text-white rounded-full font-black text-[10px]">
                                  {prefix}#1
                                </span>
                              );
                            }
                            if (rk !== null && rk !== undefined && rk <= 3) {
                              return (
                                <span className="px-2 py-0.5 bg-indigo-100 text-indigo-800 border border-indigo-200 rounded-full font-bold text-[10px]">
                                  {prefix}#{rk}
                                </span>
                              );
                            }
                            if (rk !== null && rk !== undefined) {
                              return (
                                <span className="px-2 py-0.5 bg-amber-100 text-amber-800 border border-amber-200 rounded-full font-bold text-[10px]">
                                  {prefix}#{rk}
                                </span>
                              );
                            }
                            return (
                              <span className="px-2 py-0.5 bg-red-100 text-red-700 rounded-full font-bold text-[10px]">
                                {prefix}Miss
                              </span>
                            );
                          };

                          const renderAlgoCell = (algoKey) => {
                            const rkL2F = ranksByAlgo[algoKey]?.lost_to_found;
                            const rkF2L = ranksByAlgo[algoKey]?.found_to_lost;
                            const sc = algoScores[algoKey];
                            const isCurrent = algoKey === selectedAlgorithm;
                            return (
                              <td
                                key={algoKey}
                                className={`py-2.5 px-2.5 text-center ${isCurrent ? 'bg-emerald-50/70' : ''}`}
                              >
                                <div className="flex flex-col items-center gap-1">
                                  {evalDirection === 'lost_to_found' && renderRankBadge(rkL2F)}
                                  {evalDirection === 'found_to_lost' && renderRankBadge(rkF2L)}
                                  {evalDirection === 'bidirectional' && (
                                    <div className="flex items-center gap-1">
                                      {renderRankBadge(rkL2F, 'L:')}
                                      {renderRankBadge(rkF2L, 'F:')}
                                    </div>
                                  )}
                                  <span className="font-mono text-[11px] font-semibold text-gray-700">
                                    {sc !== undefined ? formatPercent(sc) : '-'}
                                  </span>
                                </div>
                              </td>
                            );
                          };

                          const renderComboCell = (comboKey) => {
                            const rCombo =
                              item.ranks_matrix?.[selectedAlgorithm]?.[comboKey] ||
                              item.ranks_by_combo?.[comboKey];
                            const rkL2F = rCombo?.lost_to_found;
                            const rkF2L = rCombo?.found_to_lost;
                            const sc =
                              s.matrix_scores?.[selectedAlgorithm]?.[comboKey] ??
                              s.combo_scores?.[comboKey];
                            const isCurrent = comboKey === selectedCombo;
                            return (
                              <td
                                key={comboKey}
                                className={`py-2.5 px-2 text-center ${isCurrent ? 'bg-indigo-50/80' : ''}`}
                              >
                                <div className="flex flex-col items-center gap-1">
                                  {evalDirection === 'lost_to_found' && renderRankBadge(rkL2F)}
                                  {evalDirection === 'found_to_lost' && renderRankBadge(rkF2L)}
                                  {evalDirection === 'bidirectional' && (
                                    <div className="flex items-center gap-1">
                                      {renderRankBadge(rkL2F, 'L:')}
                                      {renderRankBadge(rkF2L, 'F:')}
                                    </div>
                                  )}
                                  <span className="font-mono text-[10px] font-semibold text-gray-700">
                                    {sc !== undefined ? formatPercent(sc) : '-'}
                                  </span>
                                </div>
                              </td>
                            );
                          };

                          return (
                            <tr key={item.ground_truth_id} className="hover:bg-gray-50">
                              <td className="py-2.5 px-2 text-center font-mono font-bold text-gray-400">
                                {idx + 1}
                              </td>
                              <td className="py-2.5 px-3">
                                <p className="font-bold text-gray-900">{item.lost_post?.title}</p>
                                <p className="text-[10px] text-gray-500">
                                  📂 {item.lost_post?.category_name || 'N/A'} • 📍 {item.lost_post?.location_name || 'N/A'}
                                </p>
                                {evalDirection !== 'lost_to_found' && item.top1_competitor_f2l && r2 !== 1 && (
                                  <p className="text-[10px] text-rose-700 bg-rose-50 border border-rose-200 rounded-md px-1.5 py-0.5 mt-1 inline-block font-semibold">
                                    ⚠️ Đứng #1 F→L: &quot;{item.top1_competitor_f2l.title}&quot; ({formatPercent(item.top1_competitor_f2l.score)})
                                  </p>
                                )}
                              </td>
                              <td className="py-2.5 px-3">
                                <p className="font-bold text-gray-900">{item.found_post?.title}</p>
                                <p className="text-[10px] text-gray-500">
                                  📂 {item.found_post?.category_name || 'N/A'} • 📍 {item.found_post?.location_name || 'N/A'}
                                </p>
                                {evalDirection !== 'found_to_lost' && item.top1_competitor && r1 !== 1 && (
                                  <p className="text-[10px] text-amber-800 bg-amber-50 border border-amber-200 rounded-md px-1.5 py-0.5 mt-1 inline-block font-semibold">
                                    ⚠️ Đứng #1 L→F: &quot;{item.top1_competitor.title}&quot; ({formatPercent(item.top1_competitor.score)})
                                  </p>
                                )}
                              </td>
                              <td className="py-2.5 px-2 text-center text-[10px]">
                                <div className="flex flex-col items-center gap-0.5">
                                  <span className="px-1.5 py-0.5 bg-gray-100 rounded border border-gray-200 font-mono font-bold text-gray-700">
                                    BBox: {item.lost_post?.embedded_count || 0}×{item.found_post?.embedded_count || 0}
                                  </span>
                                  <span className="text-gray-600 font-medium">
                                    Cat: <strong>{formatPercent(s.category_score, 0)}</strong> • Loc: <strong>{formatPercent(s.location_score, 0)}</strong> • Time: <strong>{formatPercent(s.time_score, 0)}</strong>
                                  </span>
                                  {s.canonical_group_lost && (
                                    <span className="text-[9px] text-indigo-700 bg-indigo-50 px-1.5 py-0.2 rounded font-semibold">
                                      Nhóm: {s.canonical_group_lost} ↔ {s.canonical_group_found || '?'}
                                    </span>
                                  )}
                                </div>
                              </td>
                              {detailViewMode === 'group_b'
                                ? GROUP_B_COMBINATIONS.map((c) => renderComboCell(c.key))
                                : GROUP_A_ALGORITHMS.map((a) => renderAlgoCell(a.key))}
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

                {/* TOP-K MATCHING POSTS PANEL (Hiển thị bài viết tương đồng ngay sau CLIP Embedding + L2 kèm điểm của 5 thuật toán Nhóm A) */}
                {isMatchesOpen && (
                  <div className="border-t-2 border-emerald-200 bg-gradient-to-b from-emerald-50/50 to-slate-50 p-5 space-y-4">
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                      <div>
                        <h5 className="text-sm sm:text-base font-black text-emerald-900 flex items-center gap-2 uppercase tracking-tight">
                          <GitCompare size={18} className="text-emerald-600" />
                          Top-{postMatches.length} Bài Viết Đối Ứng Tương Đồng Nhất (Thuần Vector L2 CLIP — Nhóm A)
                        </h5>
                        <p className="text-xs text-gray-600 mt-0.5">
                          Đang xếp hạng theo: <strong>{GROUP_A_ALGORITHMS.find((a) => a.key === selectedAlgorithm)?.fullName || selectedAlgorithm}</strong> • Hiển thị đồng thời điểm của cả 5 thuật toán Nhóm A
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <select
                          value={selectedAlgorithm}
                          onChange={(e) => handleAlgorithmChange(e.target.value)}
                          className="px-2.5 py-1.5 text-xs font-bold bg-white text-emerald-950 border border-emerald-300 rounded-xl"
                        >
                          {GROUP_A_ALGORITHMS.map((algo) => (
                            <option key={algo.key} value={algo.key}>
                              {algo.shortName}
                            </option>
                          ))}
                        </select>
                        <button
                          onClick={() => setOpenMatchesPostId(null)}
                          className="px-3 py-1.5 text-xs bg-white hover:bg-gray-100 text-gray-700 border border-gray-200 rounded-xl font-bold flex items-center gap-1 shadow-2xs"
                        >
                          <X size={14} /> Đóng
                        </button>
                      </div>
                    </div>

                    {postMatches.length === 0 ? (
                      <div className="p-8 text-center text-sm text-gray-500 bg-white rounded-2xl border border-gray-200">
                        Không có bài đăng đối ứng nào vượt ngưỡng tương đồng ảnh.
                      </div>
                    ) : (
                      <div className="space-y-3.5">
                        {postMatches.map((m, index) => {
                          const s = m.scores || {};
                          const algoScores = s.algo_scores || {};
                          const cp = m.candidate_post || {};
                          const isCandLost = cp.post_type === 'lost';
                          const totalPct = ((s.total_score || 0) * 100).toFixed(1);

                          return (
                            <div
                              key={m.match_id}
                              className="bg-white rounded-2xl border border-emerald-200/90 p-4 sm:p-5 shadow-xs hover:shadow-md transition-all space-y-4"
                            >
                              {/* Row 1: Rank + Post Details + Active Algorithm Score Highlight */}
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

                                {/* Big Active Algorithm Score Box */}
                                <div className="bg-emerald-50 border border-emerald-200 rounded-2xl px-4 py-3 text-right flex-shrink-0 min-w-[165px]">
                                  <p className="text-[10px] font-extrabold uppercase text-emerald-700 tracking-wider">
                                    Điểm Ảnh ({GROUP_A_ALGORITHMS.find((a) => a.key === selectedAlgorithm)?.shortName})
                                  </p>
                                  <p className="text-2xl sm:text-3xl font-black text-emerald-700 leading-tight mt-0.5">
                                    {totalPct}%
                                  </p>
                                  <p className="text-[11px] font-mono text-emerald-800/80">
                                    Raw: {formatScoreRaw(s.total_score)} • Khớp {s.matched_views_count || 1} góc
                                  </p>
                                </div>
                              </div>

                              {/* Row 2: 5-Column Group A Algorithms Score Breakdown */}
                              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 bg-slate-50 p-3 rounded-xl border border-slate-200/80">
                                {GROUP_A_ALGORITHMS.map((algo) => {
                                  const isCurrent = algo.key === selectedAlgorithm;
                                  const val = algoScores[algo.key] ?? s.image_score;
                                  return (
                                    <div
                                      key={algo.key}
                                      onClick={() => handleAlgorithmChange(algo.key)}
                                      className={`p-2.5 rounded-lg cursor-pointer transition-all ${
                                        isCurrent
                                          ? 'bg-emerald-600 text-white shadow-xs'
                                          : 'bg-white border border-gray-200 hover:border-emerald-300'
                                      }`}
                                    >
                                      <div className={`flex items-center justify-between text-[10px] font-bold uppercase ${
                                        isCurrent ? 'text-white opacity-95' : 'text-gray-700'
                                      }`}>
                                        <span>{algo.shortName}</span>
                                        {isCurrent && (
                                          <span className="bg-white/20 px-1.5 py-0.2 rounded text-[9px]">
                                            Đang chọn
                                          </span>
                                        )}
                                      </div>
                                      <p className={`text-lg font-black mt-0.5 ${
                                        isCurrent ? 'text-white' : 'text-indigo-700'
                                      }`}>
                                        {formatPercent(val)}
                                      </p>
                                      <p className={`text-[10px] font-mono ${
                                        isCurrent ? 'text-white/90' : 'text-gray-500'
                                      }`}>
                                        Raw: {formatScoreRaw(val)}
                                      </p>
                                    </div>
                                  );
                                })}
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
