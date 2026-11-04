import React, { useState, useEffect, useRef } from 'react';
import {
  UploadCloud,
  X,
  MapPin,
  Calendar,
  Type,
  AlignLeft,
  Sparkles,
  ArrowRight,
  AlertTriangle,
  CheckCircle2,
  FolderKanban,
  ScanSearch,
  Cpu,
  GitCompare,
  ImagePlus,
  Star,
  AlertCircle,
} from 'lucide-react';
import { getCategories, createPost } from '../api';

const CreatePostForm = ({ onNavigateToDetection, initialPostType = 'lost' }) => {
  const [categories, setCategories] = useState([]);
  const [formData, setFormData] = useState({
    post_type: initialPostType || 'lost',
    category_id: '',
    title: '',
    description: '',
    location_name: '',
    event_time: '',
  });
  const [files, setFiles] = useState([]);
  const [previews, setPreviews] = useState([]);
  const [loading, setLoading] = useState(false);
  const [statusAlert, setStatusAlert] = useState(null); // { type: 'success' | 'error', text: string }
  const [lastCreatedPost, setLastCreatedPost] = useState(null);
  const fileInputRef = useRef(null);

  useEffect(() => {
    const fetchCategories = async () => {
      try {
        const data = await getCategories();
        setCategories(data);
        if (data.length > 0) {
          setFormData((prev) => ({ ...prev, category_id: data[0].id }));
        }
      } catch (error) {
        console.error('Lỗi khi lấy danh mục:', error);
      }
    };
    fetchCategories();
  }, []);

  const isLost = formData.post_type === 'lost';

  const handleChange = (e) => {
    const { name, value } = e.target;
    setFormData((prev) => ({ ...prev, [name]: value }));
  };

  const handleTypeSelect = (type) => {
    setFormData((prev) => ({ ...prev, post_type: type }));
  };

  const handleFileChange = (e) => {
    const selectedFiles = Array.from(e.target.files);
    addFiles(selectedFiles);
  };

  const addFiles = (selectedFiles) => {
    const validFiles = selectedFiles.filter((file) => file.type.startsWith('image/'));
    setFiles((prev) => [...prev, ...validFiles]);

    const newPreviews = validFiles.map((file) => URL.createObjectURL(file));
    setPreviews((prev) => [...prev, ...newPreviews]);
    if (validFiles.length > 0 && statusAlert?.type === 'error') {
      setStatusAlert(null);
    }
  };

  const removeFile = (index) => {
    setFiles((prev) => prev.filter((_, i) => i !== index));
    setPreviews((prev) => {
      URL.revokeObjectURL(prev[index]);
      return prev.filter((_, i) => i !== index);
    });
  };

  const handleDragOver = (e) => {
    e.preventDefault();
  };

  const handleDrop = (e) => {
    e.preventDefault();
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      addFiles(Array.from(e.dataTransfer.files));
      e.dataTransfer.clearData();
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (files.length === 0) {
      setStatusAlert({
        type: 'error',
        text: 'Vui lòng tải lên ít nhất 1 hình ảnh đồ vật để AI có thể phân tích và đối sánh.',
      });
      return;
    }

    setLoading(true);
    setStatusAlert(null);

    try {
      const submitData = new FormData();
      submitData.append('post_type', formData.post_type);
      submitData.append('category_id', formData.category_id);
      submitData.append('title', formData.title);
      if (formData.description) submitData.append('description', formData.description);
      if (formData.location_name) submitData.append('location_name', formData.location_name);

      if (formData.event_time) {
        const isoDate = new Date(formData.event_time).toISOString();
        submitData.append('event_time', isoDate);
      }

      files.forEach((file) => {
        submitData.append('files', file);
      });

      const response = await createPost(submitData);
      setStatusAlert({
        type: 'success',
        text: 'Đăng tin thành công! Hệ thống AI DINO-X & CLIP đang tự động phân tích vật thể và tìm bài viết tương đồng.',
      });
      setLastCreatedPost(response);

      // Reset form
      setFormData((prev) => ({
        ...prev,
        title: '',
        description: '',
        location_name: '',
        event_time: '',
      }));
      setFiles([]);
      setPreviews([]);
    } catch (error) {
      console.error(error);
      setStatusAlert({
        type: 'error',
        text: `Không thể tạo bài đăng: ${error.response?.data?.detail || error.message}`,
      });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="max-w-6xl mx-auto space-y-6">
      {/* Status Banner Alert */}
      {statusAlert && (
        <div
          role="status"
          aria-atomic="true"
          className={`p-5 rounded-2xl border shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4 transition-all ${
            statusAlert.type === 'success'
              ? 'bg-emerald-50/90 border-emerald-200 text-emerald-900'
              : 'bg-rose-50/90 border-rose-200 text-rose-900'
          }`}
        >
          <div className="flex items-start gap-3">
            {statusAlert.type === 'success' ? (
              <CheckCircle2 size={22} className="text-emerald-600 shrink-0 mt-0.5" aria-hidden="true" />
            ) : (
              <AlertCircle size={22} className="text-rose-600 shrink-0 mt-0.5" aria-hidden="true" />
            )}
            <div>
              <p className="text-sm font-bold">
                {statusAlert.type === 'success' ? 'Đã lưu bài đăng vào hệ thống' : 'Yêu cầu bổ sung thông tin'}
              </p>
              <p className="text-xs sm:text-sm mt-0.5 opacity-90">{statusAlert.text}</p>
            </div>
          </div>

          {statusAlert.type === 'success' && lastCreatedPost && onNavigateToDetection && (
            <button
              type="button"
              onClick={onNavigateToDetection}
              className="inline-flex items-center gap-2 px-4 py-2.5 bg-emerald-600 hover:bg-emerald-700 text-white text-xs sm:text-sm font-bold rounded-xl shadow-xs transition-all shrink-0 cursor-pointer"
            >
              <Sparkles size={15} aria-hidden="true" />
              <span>Xem Kết Quả AI & Đối Sánh</span>
              <ArrowRight size={15} aria-hidden="true" />
            </button>
          )}
        </div>
      )}

      <form onSubmit={handleSubmit} className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left Column: Semantic Post Type + Detailed Information (7 cols) */}
        <div className="lg:col-span-7 bg-white rounded-2xl border border-slate-200/80 shadow-xs overflow-hidden">
          {/* Dynamic Top Accent Bar */}
          <div
            className={`h-2 w-full transition-colors duration-300 ${
              isLost
                ? 'bg-gradient-to-r from-rose-500 via-rose-600 to-orange-500'
                : 'bg-gradient-to-r from-emerald-500 via-emerald-600 to-teal-500'
            }`}
          />

          <div className="p-6 sm:p-8 space-y-6">
            {/* Step 1: Semantic Post Type Selector */}
            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <label className="text-xs font-extrabold uppercase tracking-wider text-slate-500">
                  1. Chọn phân loại tin đăng
                </label>
                <span
                  className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-bold ${
                    isLost
                      ? 'bg-rose-50 text-rose-700 border border-rose-200'
                      : 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                  }`}
                >
                  {isLost ? (
                    <>
                      <AlertTriangle size={12} aria-hidden="true" />
                      Chế độ: Tìm đồ thất lạc
                    </>
                  ) : (
                    <>
                      <CheckCircle2 size={12} aria-hidden="true" />
                      Chế độ: Báo nhặt được đồ
                    </>
                  )}
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                {/* LOST Option Card */}
                <button
                  type="button"
                  onClick={() => handleTypeSelect('lost')}
                  className={`p-4 rounded-2xl border-2 text-left transition-all cursor-pointer flex items-start gap-3.5 ${
                    isLost
                      ? 'border-rose-500 bg-rose-50/70 shadow-sm ring-4 ring-rose-500/10'
                      : 'border-slate-200 bg-white hover:border-rose-200 hover:bg-rose-50/20'
                  }`}
                >
                  <div
                    className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 transition-colors ${
                      isLost ? 'bg-rose-600 text-white' : 'bg-rose-50 text-rose-600'
                    }`}
                  >
                    <AlertTriangle size={20} aria-hidden="true" />
                  </div>
                  <div>
                    <p className={`text-sm font-extrabold ${isLost ? 'text-rose-900' : 'text-slate-800'}`}>
                      Tôi Bị Mất Đồ (Lost)
                    </p>
                    <p className="text-xs text-slate-500 mt-0.5 leading-snug">
                      Đăng thông tin đồ vật bị thất lạc để hệ thống tìm người nhặt được.
                    </p>
                  </div>
                </button>

                {/* FOUND Option Card */}
                <button
                  type="button"
                  onClick={() => handleTypeSelect('found')}
                  className={`p-4 rounded-2xl border-2 text-left transition-all cursor-pointer flex items-start gap-3.5 ${
                    !isLost
                      ? 'border-emerald-500 bg-emerald-50/70 shadow-sm ring-4 ring-emerald-500/10'
                      : 'border-slate-200 bg-white hover:border-emerald-200 hover:bg-emerald-50/20'
                  }`}
                >
                  <div
                    className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 transition-colors ${
                      !isLost ? 'bg-emerald-600 text-white' : 'bg-emerald-50 text-emerald-600'
                    }`}
                  >
                    <CheckCircle2 size={20} aria-hidden="true" />
                  </div>
                  <div>
                    <p className={`text-sm font-extrabold ${!isLost ? 'text-emerald-900' : 'text-slate-800'}`}>
                      Tôi Nhặt Được (Found)
                    </p>
                    <p className="text-xs text-slate-500 mt-0.5 leading-snug">
                      Đăng thông tin đồ vật nhặt được để kết nối với chủ nhân.
                    </p>
                  </div>
                </button>
              </div>
            </div>

            <hr className="border-slate-100" />

            {/* Step 2: Core Item Metadata */}
            <div className="space-y-5">
              <label className="block text-xs font-extrabold uppercase tracking-wider text-slate-500">
                2. Thông tin nhận dạng đồ vật
              </label>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <label
                    htmlFor="post-title"
                    className="text-xs sm:text-sm font-bold text-slate-700 flex items-center gap-1.5"
                  >
                    <Type size={15} className="text-slate-400" aria-hidden="true" />
                    <span>Tiêu đề tin đăng <span className="text-rose-500">*</span></span>
                  </label>
                  <input
                    id="post-title"
                    required
                    type="text"
                    name="title"
                    value={formData.title}
                    onChange={handleChange}
                    placeholder={
                      isLost
                        ? 'VD: Rơi ví da màu đen gần cổng Bách Khoa...'
                        : 'VD: Nhặt được chìa khóa xe Honda tại thư viện...'
                    }
                    className="w-full px-3.5 py-2.5 text-sm rounded-xl border border-slate-200 bg-slate-50/50 focus:bg-white focus:border-indigo-500 focus:ring-3 focus:ring-indigo-500/15 outline-none transition-all"
                  />
                </div>

                <div className="space-y-1.5">
                  <label
                    htmlFor="post-category"
                    className="text-xs sm:text-sm font-bold text-slate-700 flex items-center gap-1.5"
                  >
                    <FolderKanban size={15} className="text-slate-400" aria-hidden="true" />
                    <span>Danh mục đồ vật <span className="text-rose-500">*</span></span>
                  </label>
                  <select
                    id="post-category"
                    required
                    name="category_id"
                    value={formData.category_id}
                    onChange={handleChange}
                    className="w-full px-3.5 py-2.5 text-sm rounded-xl border border-slate-200 bg-slate-50/50 focus:bg-white focus:border-indigo-500 focus:ring-3 focus:ring-indigo-500/15 outline-none transition-all cursor-pointer"
                  >
                    {categories.map((cat) => (
                      <option key={cat.id} value={cat.id}>
                        {cat.name_vi || cat.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="post-description"
                  className="text-xs sm:text-sm font-bold text-slate-700 flex items-center gap-1.5"
                >
                  <AlignLeft size={15} className="text-slate-400" aria-hidden="true" />
                  <span>Mô tả đặc điểm chi tiết</span>
                </label>
                <textarea
                  id="post-description"
                  name="description"
                  value={formData.description}
                  onChange={handleChange}
                  rows="3"
                  placeholder="Mô tả màu sắc, nhãn hiệu, vết xước hoặc đặc điểm nhận dạng riêng biệt để tăng độ chính xác khi đối sánh..."
                  className="w-full px-3.5 py-2.5 text-sm rounded-xl border border-slate-200 bg-slate-50/50 focus:bg-white focus:border-indigo-500 focus:ring-3 focus:ring-indigo-500/15 outline-none transition-all resize-none"
                />
              </div>

              {/* Location & Time */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <label
                    htmlFor="post-location"
                    className="text-xs sm:text-sm font-bold text-slate-700 flex items-center gap-1.5"
                  >
                    <MapPin size={15} className="text-teal-600" aria-hidden="true" />
                    <span>Địa điểm {isLost ? 'bị mất' : 'nhặt được'}</span>
                  </label>
                  <input
                    id="post-location"
                    type="text"
                    name="location_name"
                    value={formData.location_name}
                    onChange={handleChange}
                    placeholder="VD: Giảng đường D3, ĐH Bách Khoa Hà Nội"
                    className="w-full px-3.5 py-2.5 text-sm rounded-xl border border-slate-200 bg-slate-50/50 focus:bg-white focus:border-indigo-500 focus:ring-3 focus:ring-indigo-500/15 outline-none transition-all"
                  />
                </div>

                <div className="space-y-1.5">
                  <label
                    htmlFor="post-time"
                    className="text-xs sm:text-sm font-bold text-slate-700 flex items-center gap-1.5"
                  >
                    <Calendar size={15} className="text-amber-600" aria-hidden="true" />
                    <span>Thời điểm xảy ra</span>
                  </label>
                  <input
                    id="post-time"
                    type="datetime-local"
                    name="event_time"
                    value={formData.event_time}
                    onChange={handleChange}
                    className="w-full px-3.5 py-2.5 text-sm rounded-xl border border-slate-200 bg-slate-50/50 focus:bg-white focus:border-indigo-500 focus:ring-3 focus:ring-indigo-500/15 outline-none transition-all text-slate-700"
                  />
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Right Column: Interactive Media Studio & Submit (5 cols) */}
        <div className="lg:col-span-5 space-y-6">
          <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs p-6 space-y-5">
            <div className="flex items-center justify-between">
              <label className="text-xs font-extrabold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
                <ImagePlus size={15} className="text-indigo-600" aria-hidden="true" />
                <span>3. Hình ảnh đồ vật <span className="text-rose-500">*</span></span>
              </label>
              <span className="text-xs font-semibold text-slate-500">
                Đã chọn: <strong className="text-indigo-600">{files.length}</strong> ảnh
              </span>
            </div>

            {/* Drag and Drop Area */}
            <div
              onDragOver={handleDragOver}
              onDrop={handleDrop}
              onClick={() => fileInputRef.current.click()}
              className={`border-2 border-dashed rounded-2xl p-7 flex flex-col items-center justify-center text-center cursor-pointer transition-all group ${
                isLost
                  ? 'border-rose-200 bg-rose-50/30 hover:bg-rose-50/60 hover:border-rose-300'
                  : 'border-emerald-200 bg-emerald-50/30 hover:bg-emerald-50/60 hover:border-emerald-300'
              }`}
            >
              <div
                className={`w-14 h-14 rounded-2xl flex items-center justify-center mb-3 group-hover:scale-105 transition-transform shadow-xs ${
                  isLost ? 'bg-rose-100 text-rose-600' : 'bg-emerald-100 text-emerald-600'
                }`}
              >
                <UploadCloud size={28} aria-hidden="true" />
              </div>
              <p className="text-sm font-bold text-slate-800">
                Kéo thả ảnh vào đây hoặc nhấn để chọn ảnh
              </p>
              <p className="text-xs text-slate-500 mt-1 max-w-xs">
                Hỗ trợ tải lên nhiều góc chụp (JPG, PNG, WEBP). Hệ thống AI sẽ quét toàn bộ các ảnh.
              </p>
              <input
                type="file"
                multiple
                accept="image/*"
                className="hidden"
                ref={fileInputRef}
                onChange={handleFileChange}
              />
            </div>

            {/* Selected Image Previews Grid */}
            {previews.length > 0 && (
              <div className="space-y-2">
                <p className="text-xs font-bold text-slate-600">
                  Danh sách ảnh tải lên ({previews.length} ảnh):
                </p>
                <div className="grid grid-cols-3 gap-3 max-h-60 overflow-y-auto pr-1">
                  {previews.map((src, index) => (
                    <div
                      key={index}
                      className="relative group aspect-square rounded-xl overflow-hidden border border-slate-200 bg-slate-100 shadow-2xs"
                    >
                      <img
                        src={src}
                        alt={`Ảnh tải lên ${index + 1}`}
                        className="w-full h-full object-cover"
                      />
                      <span className="absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded bg-slate-900/75 text-white text-[10px] font-bold">
                        #{index + 1}
                      </span>
                      <button
                        type="button"
                        aria-label={`Xoá ảnh số ${index + 1}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          removeFile(index);
                        }}
                        className="absolute top-1.5 right-1.5 bg-rose-600 hover:bg-rose-700 text-white p-1 rounded-lg opacity-90 group-hover:opacity-100 transition-opacity cursor-pointer shadow-xs"
                      >
                        <X size={13} aria-hidden="true" />
                      </button>
                      {index === 0 && (
                        <div className="absolute bottom-0 inset-x-0 bg-amber-500/95 text-white text-[10px] font-extrabold text-center py-1 flex items-center justify-center gap-1">
                          <Star size={10} fill="currentColor" aria-hidden="true" />
                          <span>ẢNH CHÍNH</span>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Dynamic Semantic Submit Button */}
            <button
              type="submit"
              disabled={loading}
              className={`w-full py-3.5 px-6 rounded-xl font-extrabold text-sm text-white shadow-md transition-all active:scale-[0.99] flex items-center justify-center gap-2 cursor-pointer disabled:opacity-60 ${
                isLost
                  ? 'bg-gradient-to-r from-rose-600 to-rose-500 hover:from-rose-700 hover:to-rose-600 shadow-rose-500/20'
                  : 'bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 shadow-emerald-500/20'
              }`}
            >
              {loading ? (
                <>
                  <span className="w-5 h-5 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  <span>Đang tải ảnh & kích hoạt AI DINO-X...</span>
                </>
              ) : isLost ? (
                <>
                  <AlertTriangle size={17} aria-hidden="true" />
                  <span>Đăng Tin Báo Mất Đồ & Tìm Kiếm Ngay</span>
                </>
              ) : (
                <>
                  <CheckCircle2 size={17} aria-hidden="true" />
                  <span>Đăng Tin Nhặt Được Đồ & Kết Nối Chủ Nhân</span>
                </>
              )}
            </button>
          </div>

          {/* AI Pipeline Trust Card */}
          <div className="bg-gradient-to-br from-indigo-950 via-slate-900 to-slate-900 text-white rounded-2xl p-5 border border-indigo-500/20 shadow-sm space-y-3.5">
            <div className="flex items-center gap-2 text-indigo-300 text-xs font-extrabold uppercase tracking-wider">
              <Sparkles size={14} aria-hidden="true" />
              <span>Quy trình AI xử lý tự động sau khi đăng</span>
            </div>
            <div className="space-y-2.5 text-xs text-slate-300">
              <div className="flex items-start gap-2.5">
                <div className="w-6 h-6 rounded-lg bg-indigo-500/20 border border-indigo-400/30 flex items-center justify-center text-indigo-300 shrink-0 mt-0.5">
                  <ScanSearch size={13} aria-hidden="true" />
                </div>
                <p>
                  <strong className="text-white">Bước 1 — DINO-X Detection:</strong> Tự động khoanh vùng tọa độ bbox và cắt rời (crop) từng vật thể trong mọi bức ảnh.
                </p>
              </div>
              <div className="flex items-start gap-2.5">
                <div className="w-6 h-6 rounded-lg bg-violet-500/20 border border-violet-400/30 flex items-center justify-center text-violet-300 shrink-0 mt-0.5">
                  <Cpu size={13} aria-hidden="true" />
                </div>
                <p>
                  <strong className="text-white">Bước 2 — CLIP 512D L2 Vector:</strong> Mã hóa đặc trưng hình ảnh thành vector 512 chiều chuẩn hóa L2.
                </p>
              </div>
              <div className="flex items-start gap-2.5">
                <div className="w-6 h-6 rounded-lg bg-emerald-500/20 border border-emerald-400/30 flex items-center justify-center text-emerald-300 shrink-0 mt-0.5">
                  <GitCompare size={13} aria-hidden="true" />
                </div>
                <p>
                  <strong className="text-white">Bước 3 — 4-Signal Matching:</strong> Kết hợp độ giống ảnh, nhóm đồ vật chuẩn, địa điểm và thời gian để gợi ý Top-K bài khớp.
                </p>
              </div>
            </div>
          </div>
        </div>
      </form>
    </div>
  );
};

export default CreatePostForm;
