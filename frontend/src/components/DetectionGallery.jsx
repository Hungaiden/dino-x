import React, { useState, useEffect } from 'react';
import { 
  Sparkles, 
  RefreshCw, 
  Search, 
  Filter, 
  Tag, 
  MapPin, 
  Calendar, 
  Maximize2, 
  X, 
  CheckCircle2, 
  Clock, 
  AlertCircle, 
  Star,
  Layers,
  ChevronRight,
  Zap,
  Cpu
} from 'lucide-react';
import { 
  getDetectionFeed, 
  getDetectionStats, 
  triggerBackfill, 
  triggerPostDetection, 
  getCategories,
  getEmbeddingStats,
  triggerEmbeddingBackfill,
  triggerSingleEmbedding
} from '../api';

const DetectionGallery = () => {
  const [feed, setFeed] = useState([]);
  const [stats, setStats] = useState(null);
  const [embeddingStats, setEmbeddingStats] = useState(null);
  const [categories, setCategories] = useState([]);
  const [loading, setLoading] = useState(true);

  // Filters
  const [statusFilter, setStatusFilter] = useState('all');
  const [selectedCategory, setSelectedCategory] = useState('');
  const [search, setSearch] = useState('');

  // Actions state
  const [backfilling, setBackfilling] = useState(false);
  const [embeddingBackfilling, setEmbeddingBackfilling] = useState(false);
  const [reprocessingPostId, setReprocessingPostId] = useState(null);
  const [previewImage, setPreviewImage] = useState(null);
  const [message, setMessage] = useState(null);

  const showNotification = (text, type = 'success') => {
    setMessage({ text, type });
    setTimeout(() => setMessage(null), 4000);
  };

  const loadData = async () => {
    try {
      setLoading(true);
      const [feedData, statsData, catData, embData] = await Promise.all([
        getDetectionFeed({
          status_filter: statusFilter,
          category_id: selectedCategory || undefined,
          search: search.trim() || undefined,
          limit: 30,
        }),
        getDetectionStats(),
        getCategories(),
        getEmbeddingStats().catch(() => null),
      ]);

      setFeed(feedData);
      setStats(statsData);
      setCategories(catData);
      if (embData) setEmbeddingStats(embData);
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
      showNotification(`⚡ Đã xử lý ${res.successful}/${res.processed} ảnh qua DINO-X!`, 'success');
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
      showNotification(`🧠 CLIP: Đã sinh vector cho ${res.embedded} vật thể (Bỏ qua: ${res.skipped}, Lỗi: ${res.failed})!`, 'success');
      loadData();
    } catch (err) {
      showNotification(`Lỗi chạy Backfill Embedding: ${err.response?.data?.detail || err.message}`, 'error');
    } finally {
      setEmbeddingBackfilling(false);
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
      const res = await triggerPostDetection(postId, true);
      showNotification('Đã phân tích lại bài đăng bằng DINO-X thành công!', 'success');
      loadData();
    } catch (err) {
      showNotification(`Lỗi phân tích: ${err.response?.data?.detail || err.message}`, 'error');
    } finally {
      setReprocessingPostId(null);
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
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3.5">
          <div className="bg-white p-3.5 rounded-2xl border border-gray-100 shadow-xs">
            <p className="text-[11px] text-gray-500 font-semibold uppercase">Tổng số ảnh</p>
            <p className="text-2xl font-black text-gray-900 mt-1">{stats.total_images}</p>
            <div className="flex items-center gap-1.5 text-xs text-emerald-600 font-semibold mt-1">
              <span>Đã xong DINO-X: {stats.completed}</span>
            </div>
          </div>

          <div className="bg-white p-3.5 rounded-2xl border border-gray-100 shadow-xs">
            <p className="text-[11px] text-gray-500 font-semibold uppercase">Ảnh chờ DINO-X</p>
            <p className="text-2xl font-black text-amber-600 mt-1">{stats.pending}</p>
            <p className="text-[11px] text-gray-400 mt-1">Sẵn sàng chạy DINO-X</p>
          </div>

          <div className="bg-white p-3.5 rounded-2xl border border-gray-100 shadow-xs">
            <p className="text-[11px] text-gray-500 font-semibold uppercase">Vật thể đã crop</p>
            <p className="text-2xl font-black text-indigo-600 mt-1">{stats.total_detected_objects}</p>
            <p className="text-[11px] text-indigo-500 font-medium mt-1">Phát hiện bởi DINO-X</p>
          </div>

          <div className="bg-white p-3.5 rounded-2xl border border-purple-100 shadow-xs bg-gradient-to-br from-purple-50/30 to-transparent">
            <p className="text-[11px] text-purple-700 font-bold uppercase flex items-center gap-1">
              <Sparkles size={12} /> Đã Embed (CLIP)
            </p>
            <p className="text-2xl font-black text-purple-700 mt-1">
              {embeddingStats ? embeddingStats.embedded_objects : '...'}
            </p>
            <p className="text-[11px] text-purple-600 font-medium mt-1">Vector 512D chuẩn hoá</p>
          </div>

          <div className={`p-3.5 rounded-2xl border shadow-xs transition-all ${
            embeddingStats && embeddingStats.missing_embeddings > 0
              ? 'bg-amber-50/70 border-amber-200'
              : 'bg-white border-gray-100'
          }`}>
            <p className="text-[11px] text-amber-800 font-bold uppercase flex items-center gap-1">
              <Cpu size={12} /> Chờ Embed (CLIP)
            </p>
            <p className={`text-2xl font-black mt-1 ${
              embeddingStats && embeddingStats.missing_embeddings > 0 ? 'text-amber-700' : 'text-gray-400'
            }`}>
              {embeddingStats ? embeddingStats.missing_embeddings : '...'}
            </p>
            <p className="text-[11px] text-amber-700/80 font-medium mt-1">
              {embeddingStats && embeddingStats.missing_embeddings > 0 ? 'Cần chạy Backfill CLIP' : 'Đã đồng bộ 100%'}
            </p>
          </div>
        </div>
      )}

      {/* Actions and Filter Toolbar */}
      <div className="bg-white p-4 rounded-2xl border border-gray-100 shadow-xs flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        
        {/* Search & Filters */}
        <div className="flex flex-wrap items-center gap-3 flex-1">
          <form onSubmit={handleSearchSubmit} className="relative min-w-[200px] flex-1">
            <Search size={16} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-gray-400" />
            <input 
              type="text" 
              placeholder="Tìm theo tiêu đề bài đăng..." 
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
            <option value="all">🔍 Tất cả trạng thái</option>
            <option value="detected_only">✨ Đã có vật thể crop</option>
            <option value="pending_only">⏳ Đang chờ xử lý DINO-X</option>
            <option value="failed_only">⚠️ Bị lỗi (failed)</option>
          </select>
        </div>

        {/* Backfill buttons & refresh */}
        <div className="flex flex-wrap items-center gap-2.5 flex-shrink-0">
          {/* DINO-X Backfill */}
          <button
            onClick={() => handleRunBackfill(5)}
            disabled={backfilling}
            className="flex items-center gap-1.5 px-3.5 py-2 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white text-xs sm:text-sm font-bold rounded-xl shadow-xs transition-all active:scale-95 disabled:opacity-50"
            title="Chạy DINO-X nhận diện cho 5 ảnh cũ đang chờ trong DB"
          >
            <Zap size={15} className={backfilling ? 'animate-bounce' : ''} />
            {backfilling ? 'Đang DINO-X...' : 'Backfill DINO-X (5)'}
          </button>

          {/* CLIP Embedding Backfill */}
          <button
            onClick={() => handleRunEmbeddingBackfill(200)}
            disabled={embeddingBackfilling || (embeddingStats && embeddingStats.missing_embeddings === 0)}
            className="flex items-center gap-1.5 px-3.5 py-2 bg-gradient-to-r from-purple-600 to-pink-600 hover:from-purple-700 hover:to-pink-700 text-white text-xs sm:text-sm font-bold rounded-xl shadow-xs transition-all active:scale-95 disabled:opacity-40"
            title="Chạy mô hình CLIP sinh vector 512D cho các vật thể chưa có embedding"
          >
            <Cpu size={15} className={embeddingBackfilling ? 'animate-spin' : ''} />
            {embeddingBackfilling 
              ? 'Đang Embed CLIP...' 
              : `Backfill CLIP (${embeddingStats ? embeddingStats.missing_embeddings : 0})`}
          </button>

          <button
            onClick={loadData}
            disabled={loading}
            className="p-2 text-gray-500 hover:text-indigo-600 hover:bg-indigo-50 rounded-xl transition-all"
            title="Làm mới danh sách"
          >
            <RefreshCw size={18} className={loading ? 'animate-spin text-indigo-600' : ''} />
          </button>
        </div>
      </div>

      {/* Main Feed */}
      {loading ? (
        <div className="p-16 text-center text-gray-400 font-medium bg-white rounded-2xl border border-gray-100">
          <div className="w-8 h-8 border-3 border-indigo-600 border-t-transparent rounded-full animate-spin mx-auto mb-3"></div>
          Đang tải dữ liệu DINO-X detection...
        </div>
      ) : feed.length === 0 ? (
        <div className="p-16 text-center text-gray-400 bg-white rounded-2xl border border-dashed border-gray-200">
          Không tìm thấy bài đăng nào phù hợp với bộ lọc.
        </div>
      ) : (
        <div className="space-y-6">
          {feed.map((post) => {
            const isLost = post.post_type === 'lost';
            const isReprocessing = reprocessingPostId === post.id;
            const images = post.images || [];
            const completedCount = images.filter(img => img.processing_status === 'completed').length;
            const hasFailed = images.some(img => img.processing_status === 'failed');
            const hasPending = images.some(img => img.processing_status === 'pending');
            const allCompleted = images.length > 0 && completedCount === images.length;

            return (
              <div 
                key={post.id}
                className="bg-white rounded-2xl border border-gray-200/80 shadow-xs hover:shadow-md transition-all overflow-hidden"
              >
                {/* Post Header */}
                <div className="p-5 border-b border-gray-100 flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-gray-50/50">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full ${
                        isLost ? 'bg-red-100 text-red-700' : 'bg-emerald-100 text-emerald-700'
                      }`}>
                        {isLost ? '🔴 BỊ MẤT ĐỒ' : '🟢 NHẶT ĐƯỢC'}
                      </span>

                      <span className="text-[11px] font-semibold text-gray-700 bg-gray-200/70 px-2.5 py-0.5 rounded-full flex items-center gap-1">
                        <Tag size={11} />
                        {post.category?.name_vi || post.category?.name || 'Khác'}
                      </span>

                      <span className="text-xs text-gray-400 font-mono">
                        ID: {post.id.slice(0, 8)}...
                      </span>
                    </div>

                    <h4 className="text-base font-bold text-gray-900 mt-1">
                      {post.title}
                    </h4>

                    <div className="flex flex-wrap items-center gap-3 text-xs text-gray-400">
                      {post.location_name && (
                        <span className="flex items-center gap-1">
                          <MapPin size={12} />
                          {post.location_name}
                        </span>
                      )}
                      {post.event_time && (
                        <span className="flex items-center gap-1">
                          <Calendar size={12} />
                          {new Date(post.event_time).toLocaleDateString('vi-VN')}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Reprocess Button */}
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => handleReprocessPost(post.id)}
                      disabled={isReprocessing}
                      className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-indigo-600 hover:text-indigo-700 bg-indigo-50 hover:bg-indigo-100 rounded-xl transition-all border border-indigo-200/60 disabled:opacity-50"
                      title="Gọi lại DINO-X để nhận diện lại ảnh bài đăng này"
                    >
                      <RefreshCw size={13} className={isReprocessing ? 'animate-spin' : ''} />
                      {isReprocessing ? 'Đang phân tích...' : 'Chạy lại DINO-X'}
                    </button>
                  </div>
                </div>

                {/* Post Visual Content: Original Images vs Cropped Objects */}
                <div className="p-5 grid grid-cols-1 md:grid-cols-12 gap-6">
                  
                  {/* Original Images Gallery (Left 5 cols) */}
                  <div className="md:col-span-5 space-y-2">
                    <div className="flex items-center justify-between text-xs font-bold text-gray-700 uppercase tracking-wider">
                      <span>Ảnh Gốc ({images.length})</span>
                      <span className={`text-[10px] px-2 py-0.5 rounded-full font-bold ${
                        allCompleted
                          ? 'bg-emerald-50 text-emerald-700 border border-emerald-200' 
                          : hasFailed
                          ? 'bg-red-50 text-red-700 border border-red-200'
                          : 'bg-amber-50 text-amber-700 border border-amber-200'
                      }`}>
                        {allCompleted 
                          ? `✓ Đã xong (${completedCount}/${images.length})` 
                          : `${completedCount}/${images.length} đã xong`}
                      </span>
                    </div>

                    {images.length === 0 ? (
                      <div className="aspect-square rounded-xl bg-gray-100 border border-gray-200 flex items-center justify-center text-xs text-gray-400">
                        Chưa có ảnh
                      </div>
                    ) : images.length === 1 ? (
                      <div className="relative aspect-square rounded-xl overflow-hidden bg-gray-100 border border-gray-200 group">
                        <img 
                          src={images[0].original_url} 
                          alt={post.title} 
                          className="w-full h-full object-cover" 
                        />
                        <div className="absolute top-2 left-2 flex items-center gap-1.5">
                          <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-black/60 text-white backdrop-blur-xs">
                            #1
                          </span>
                          {images[0].is_primary && (
                            <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-amber-500 text-white flex items-center gap-1 shadow-xs">
                              <Star size={10} fill="currentColor" /> Ảnh chính
                            </span>
                          )}
                        </div>
                        <div className="absolute bottom-2 left-2">
                          <span className={`text-[10px] font-semibold px-2 py-0.5 rounded backdrop-blur-xs ${
                            images[0].processing_status === 'completed'
                              ? 'bg-emerald-600/90 text-white'
                              : images[0].processing_status === 'failed'
                              ? 'bg-red-600/90 text-white'
                              : 'bg-amber-600/90 text-white'
                          }`}>
                            {images[0].processing_status === 'completed' ? '✓ DINO-X đã quét' : images[0].processing_status === 'failed' ? '⚠️ Lỗi quét' : '⏳ Chờ quét'}
                          </span>
                        </div>
                        <button
                          onClick={() => setPreviewImage(images[0].original_url)}
                          className="absolute bottom-2 right-2 p-1.5 bg-black/60 text-white rounded-lg opacity-0 group-hover:opacity-100 transition-opacity hover:bg-black/80"
                          title="Phóng to ảnh"
                        >
                          <Maximize2 size={14} />
                        </button>
                      </div>
                    ) : (
                      <div className="grid grid-cols-2 gap-2.5 max-h-[460px] overflow-y-auto pr-1">
                        {images.map((img, idx) => (
                          <div 
                            key={img.id || idx}
                            className="relative aspect-square rounded-xl overflow-hidden bg-gray-100 border border-gray-200 group hover:border-indigo-300 transition-all cursor-pointer"
                            onClick={() => setPreviewImage(img.original_url)}
                          >
                            <img 
                              src={img.original_url} 
                              alt={`${post.title} - ảnh ${idx + 1}`} 
                              className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300" 
                            />
                            <div className="absolute top-1.5 left-1.5 flex items-center gap-1">
                              <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-black/60 text-white backdrop-blur-xs">
                                #{idx + 1}
                              </span>
                              {img.is_primary && (
                                <span className="text-[9px] font-bold px-1.5 py-0.5 rounded bg-amber-500/90 text-white flex items-center gap-0.5 shadow-xs">
                                  <Star size={9} fill="currentColor" /> Chính
                                </span>
                              )}
                            </div>
                            <div className="absolute bottom-1.5 left-1.5">
                              <span className={`text-[9px] font-semibold px-1.5 py-0.5 rounded backdrop-blur-xs ${
                                img.processing_status === 'completed'
                                  ? 'bg-emerald-600/90 text-white'
                                  : img.processing_status === 'failed'
                                  ? 'bg-red-600/90 text-white'
                                  : 'bg-amber-600/90 text-white'
                              }`}>
                                {img.processing_status === 'completed' ? '✓ Xong' : img.processing_status === 'failed' ? '⚠️ Lỗi' : '⏳ Chờ'}
                              </span>
                            </div>
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                setPreviewImage(img.original_url);
                              }}
                              className="absolute bottom-1.5 right-1.5 p-1 bg-black/60 text-white rounded opacity-0 group-hover:opacity-100 transition-opacity hover:bg-black/80"
                              title="Phóng to ảnh"
                            >
                              <Maximize2 size={12} />
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* DINO-X Detected & Cropped Objects (Right 7 cols) */}
                  <div className="md:col-span-7 space-y-2">
                    <div className="flex items-center justify-between text-xs font-bold text-gray-700 uppercase tracking-wider">
                      <span className="flex items-center gap-1.5">
                        <Sparkles size={14} className="text-indigo-600" />
                        Vật thể phát hiện & Tự động Crop ({post.detected_objects.length})
                      </span>
                    </div>

                    {post.detected_objects.length === 0 ? (
                      <div className="h-full min-h-[160px] flex flex-col items-center justify-center p-6 rounded-xl border border-dashed border-gray-200 bg-gray-50/50 text-center">
                        {allCompleted ? (
                          <>
                            <div className="w-9 h-9 rounded-full bg-gray-200 text-gray-500 flex items-center justify-center mb-2">
                              <CheckCircle2 size={18} />
                            </div>
                            <p className="text-xs font-bold text-gray-700">DINO-X đã quét xong ({images.length} ảnh)</p>
                            <p className="text-[11px] text-gray-500 mt-0.5 max-w-sm">
                              Không tìm thấy vật thể khớp với danh mục ({post.category?.name_vi || post.category?.name}) trong các ảnh này (hệ thống không tạo vật thể giả).
                            </p>
                          </>
                        ) : hasFailed ? (
                          <>
                            <AlertCircle size={22} className="text-red-500 mb-1" />
                            <p className="text-xs font-bold text-red-600">Quá trình nhận diện có ảnh bị lỗi</p>
                            <p className="text-[11px] text-gray-400 mt-0.5">Bạn có thể bấm nút "Chạy lại DINO-X" ở góc phải để thử lại.</p>
                          </>
                        ) : (
                          <>
                            <Clock size={22} className="text-amber-500 mb-1" />
                            <p className="text-xs font-bold text-amber-700">Đang chờ xử lý DINO-X (Pending)</p>
                            <p className="text-[11px] text-gray-400 mt-0.5">Bấm nút "Chạy lại DINO-X" hoặc chạy Backfill để AI phân tích ảnh này.</p>
                          </>
                        )}
                      </div>
                    ) : (
                      <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                        {post.detected_objects.map((obj, i) => (
                          <div 
                            key={obj.id || i}
                            className="bg-indigo-50/30 rounded-xl p-2.5 border border-indigo-100 flex flex-col relative group"
                          >
                            {/* Primary Badge */}
                            {obj.is_primary && (
                              <div className="absolute top-1.5 left-1.5 bg-amber-500 text-white text-[9px] font-extrabold px-1.5 py-0.5 rounded shadow-xs flex items-center gap-1 z-10">
                                <Star size={10} fill="white" /> CHÍNH
                              </div>
                            )}

                            {/* Embedding Status Badge */}
                            {obj.has_embedding ? (
                              <div 
                                className="absolute top-1.5 right-1.5 bg-purple-600 text-white text-[9px] font-extrabold px-1.5 py-0.5 rounded shadow-xs flex items-center gap-0.5 z-10" 
                                title="Đã có vector embedding CLIP 512D trong CSDL"
                              >
                                <Sparkles size={9} /> 512D
                              </div>
                            ) : (
                              <button 
                                onClick={(e) => { e.stopPropagation(); handleSingleEmbedding(obj.id); }}
                                className="absolute top-1.5 right-1.5 bg-amber-500 hover:bg-amber-600 text-white text-[9px] font-bold px-1.5 py-0.5 rounded shadow-xs flex items-center gap-0.5 z-10 transition-all active:scale-95" 
                                title="Chưa có vector. Bấm vào để sinh vector CLIP 512D ngay!"
                              >
                                <Cpu size={9} /> +Embed
                              </button>
                            )}

                            {/* Cropped Image Thumbnail */}
                            <div className="relative aspect-square rounded-lg overflow-hidden bg-gray-200 border border-gray-300/60 mb-2">
                              {obj.crop_image_url ? (
                                <>
                                  <img 
                                    src={obj.crop_image_url} 
                                    alt={obj.label} 
                                    className="w-full h-full object-cover group-hover:scale-105 transition-transform" 
                                  />
                                  <button
                                    onClick={() => setPreviewImage(obj.crop_image_url)}
                                    className="absolute bottom-1 right-1 p-1 bg-black/60 text-white rounded opacity-0 group-hover:opacity-100 transition-opacity"
                                    title="Phóng to"
                                  >
                                    <Maximize2 size={12} />
                                  </button>
                                </>
                              ) : (
                                <div className="w-full h-full flex items-center justify-center text-[10px] text-gray-400">
                                  Chưa crop
                                </div>
                              )}
                            </div>

                            {/* Meta info */}
                            <div className="space-y-0.5 text-xs">
                              <div className="font-bold text-gray-900 truncate uppercase tracking-tight text-[11px]">
                                {obj.label}
                              </div>
                              
                              <div className="flex items-center justify-between text-[10px] text-indigo-700 font-semibold">
                                <span>Độ tin cậy:</span>
                                <span>{Math.round(obj.confidence * 100)}%</span>
                              </div>

                              {obj.bbox && (
                                <div className="text-[9px] font-mono text-gray-400 truncate" title={JSON.stringify(obj.bbox)}>
                                  Box: [{obj.bbox.map(n => Math.round(n)).join(', ')}]
                                </div>
                              )}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Lightbox Modal */}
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
