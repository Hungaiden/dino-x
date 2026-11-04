import React, { useState } from 'react';
import {
  PlusCircle,
  Sparkles,
  ScanSearch,
  ShieldCheck,
  Cpu,
  GitCompare,
  AlertTriangle,
  CheckCircle2,
  Compass,
  ArrowUpRight,
} from 'lucide-react';
import CreatePostForm from './components/CreatePostForm';
import DetectionGallery from './components/DetectionGallery';

function App() {
  const [activeTab, setActiveTab] = useState('detection'); // 'detection' | 'create'
  const [defaultPostType, setDefaultPostType] = useState('lost'); // 'lost' | 'found'

  const handleOpenCreate = (type = 'lost') => {
    setDefaultPostType(type);
    setActiveTab('create');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
      {/* Top Announcement / Trust Bar */}
      <div className="bg-slate-900 text-slate-200 text-xs border-b border-slate-800">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-2 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-indigo-500/20 text-indigo-300 border border-indigo-400/30">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
              AI Engine Online
            </span>
            <span className="text-slate-300 hidden sm:inline">
              Tự động phát hiện vật thể <strong className="text-white">DINO-X</strong> • Trích xuất vector <strong className="text-white">CLIP 512D</strong> • Đối sánh đa tín hiệu <strong className="text-white">pgvector</strong>
            </span>
          </div>

          <div className="flex items-center gap-4 text-[11px] text-slate-400 font-medium">
            <span className="flex items-center gap-1">
              <ShieldCheck size={13} className="text-emerald-400" aria-hidden="true" />
              Xác thực đa góc chụp
            </span>
            <span className="hidden md:flex items-center gap-1">
              <GitCompare size={13} className="text-indigo-400" aria-hidden="true" />
              4-Signal Matching v2
            </span>
          </div>
        </div>
      </div>

      {/* Main Sticky Commercial Header */}
      <header className="sticky top-0 z-40 bg-white/85 backdrop-blur-xl border-b border-slate-200/80 shadow-xs">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-18 flex items-center justify-between gap-4">
          {/* Brand Logo */}
          <button
            type="button"
            onClick={() => setActiveTab('detection')}
            className="flex items-center gap-3.5 text-left group cursor-pointer focus:outline-none"
          >
            <div className="w-11 h-11 rounded-2xl bg-gradient-to-br from-indigo-600 via-indigo-600 to-violet-600 flex items-center justify-center text-white shadow-md shadow-indigo-500/20 group-hover:scale-105 transition-transform">
              <ScanSearch size={24} aria-hidden="true" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-display text-lg sm:text-xl font-bold tracking-tight text-slate-900">
                  DinoFind<span className="text-indigo-600">.AI</span>
                </span>
                <span className="hidden sm:inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-bold uppercase tracking-wider bg-indigo-50 text-indigo-700 border border-indigo-200/60">
                  Pro Vision
                </span>
              </div>
              <p className="text-xs text-slate-500 font-medium hidden sm:block">
                Nền tảng Tìm kiếm & Kết nối Đồ thất lạc thông minh
              </p>
            </div>
          </button>

          {/* Center Navigation Pills */}
          <nav
            aria-label="Điều hướng chính"
            className="flex items-center gap-1 p-1.5 bg-slate-100/90 border border-slate-200/70 rounded-2xl"
          >
            <button
              type="button"
              onClick={() => setActiveTab('detection')}
              className={`flex items-center gap-2 px-3.5 sm:px-4 py-2 rounded-xl text-xs sm:text-sm font-bold transition-all cursor-pointer ${
                activeTab === 'detection'
                  ? 'bg-white text-indigo-600 shadow-xs border border-slate-200/60'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-white/50'
              }`}
            >
              <Compass size={16} aria-hidden="true" />
              <span>Trung Tâm Tra Cứu & AI Matching</span>
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('create')}
              className={`flex items-center gap-2 px-3.5 sm:px-4 py-2 rounded-xl text-xs sm:text-sm font-bold transition-all cursor-pointer ${
                activeTab === 'create'
                  ? 'bg-white text-indigo-600 shadow-xs border border-slate-200/60'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-white/50'
              }`}
            >
              <PlusCircle size={16} aria-hidden="true" />
              <span>Đăng Tin Đồ Vật</span>
            </button>
          </nav>

          {/* Right Quick Semantic CTA Buttons */}
          <div className="hidden xl:flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => handleOpenCreate('lost')}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold text-rose-700 bg-rose-50 hover:bg-rose-100 border border-rose-200 transition-all cursor-pointer"
            >
              <AlertTriangle size={14} className="text-rose-600" aria-hidden="true" />
              Báo Mất Đồ
            </button>

            <button
              type="button"
              onClick={() => handleOpenCreate('found')}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold text-emerald-700 bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 transition-all cursor-pointer"
            >
              <CheckCircle2 size={14} className="text-emerald-600" aria-hidden="true" />
              Báo Nhặt Được
            </button>
          </div>
        </div>
      </header>

      {/* Contextual Hero Banner */}
      <section className="bg-white border-b border-slate-200/80">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-6">
            <div className="space-y-2 max-w-2xl">
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-indigo-50 border border-indigo-100 text-indigo-700 text-xs font-bold">
                <Sparkles size={13} aria-hidden="true" />
                <span>Công nghệ AI Nhận diện & Đối sánh Đa chiều</span>
              </div>
              <h1 className="font-display text-2xl sm:text-3xl font-extrabold text-slate-900 tracking-tight">
                {activeTab === 'detection'
                  ? 'Tra Cứu Đồ Thất Lạc & Đối Sánh Tự Động Bằng AI'
                  : 'Đăng Tin Báo Mất Hoặc Nhặt Được Đồ Vật'}
              </h1>
              <p className="text-sm text-slate-600 leading-relaxed">
                {activeTab === 'detection'
                  ? 'Hệ thống phân tách rõ ràng giữa Tin Báo Mất (Màu Đỏ Rose) và Tin Nhặt Được (Màu Xanh Emerald), tự động khoanh vùng vật thể bằng DINO-X và tìm cặp bài khớp chính xác nhất.'
                  : 'Chỉ cần tải ảnh lên, AI sẽ tự động nhận diện đồ vật, cắt ảnh chuẩn xác và quét toàn bộ cơ sở dữ liệu để gợi ý bài đăng khớp cho bạn.'}
              </p>
            </div>

            {/* Dual Semantic Action Cards in Hero */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 sm:min-w-[380px]">
              <button
                type="button"
                onClick={() => handleOpenCreate('lost')}
                className={`group p-4 rounded-2xl border text-left transition-all cursor-pointer flex items-start justify-between gap-3 ${
                  activeTab === 'create' && defaultPostType === 'lost'
                    ? 'bg-rose-50/90 border-rose-300 ring-2 ring-rose-500/20 shadow-sm'
                    : 'bg-rose-50/40 hover:bg-rose-50 border-rose-200/80'
                }`}
              >
                <div className="space-y-1">
                  <span className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-rose-700">
                    <AlertTriangle size={14} className="text-rose-600" aria-hidden="true" />
                    Tôi Bị Mất Đồ
                  </span>
                  <p className="text-xs text-slate-600 font-medium">
                    Đăng tin tìm đồ thất lạc & quét kho đồ nhặt được
                  </p>
                </div>
                <span className="p-2 rounded-xl bg-rose-600 text-white group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-transform">
                  <ArrowUpRight size={15} />
                </span>
              </button>

              <button
                type="button"
                onClick={() => handleOpenCreate('found')}
                className={`group p-4 rounded-2xl border text-left transition-all cursor-pointer flex items-start justify-between gap-3 ${
                  activeTab === 'create' && defaultPostType === 'found'
                    ? 'bg-emerald-50/90 border-emerald-300 ring-2 ring-emerald-500/20 shadow-sm'
                    : 'bg-emerald-50/40 hover:bg-emerald-50 border-emerald-200/80'
                }`}
              >
                <div className="space-y-1">
                  <span className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-emerald-700">
                    <CheckCircle2 size={14} className="text-emerald-600" aria-hidden="true" />
                    Tôi Nhặt Được Đồ
                  </span>
                  <p className="text-xs text-slate-600 font-medium">
                    Đăng tin trả lại đồ cho người đang tìm kiếm
                  </p>
                </div>
                <span className="p-2 rounded-xl bg-emerald-600 text-white group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-transform">
                  <ArrowUpRight size={15} />
                </span>
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* Main Content Workspace */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8">
        {activeTab === 'create' ? (
          <CreatePostForm
            key={defaultPostType}
            initialPostType={defaultPostType}
            onNavigateToDetection={() => setActiveTab('detection')}
          />
        ) : (
          <DetectionGallery onNavigateToCreate={handleOpenCreate} />
        )}
      </main>

      {/* Commercial Footer */}
      <footer className="bg-white border-t border-slate-200/80 mt-auto">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-slate-500">
          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-lg bg-indigo-600 flex items-center justify-center text-white">
              <ScanSearch size={15} aria-hidden="true" />
            </div>
            <span className="font-bold text-slate-800">DinoFind.AI Platform</span>
            <span>— Hệ thống tìm kiếm đồ thất lạc bằng thị giác máy tính</span>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-100 text-slate-700 font-medium">
              <Sparkles size={12} className="text-indigo-600" aria-hidden="true" />
              DINO-X Object Detection
            </span>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-100 text-slate-700 font-medium">
              <Cpu size={12} className="text-violet-600" aria-hidden="true" />
              CLIP ViT-B/32 (512D L2)
            </span>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-100 text-slate-700 font-medium">
              <GitCompare size={12} className="text-emerald-600" aria-hidden="true" />
              4-Signal Matching Engine
            </span>
          </div>
        </div>
      </footer>
    </div>
  );
}

export default App;
