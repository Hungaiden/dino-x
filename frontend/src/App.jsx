import React, { useState } from 'react';
import { PlusCircle, Sparkles, Database, MapPin } from 'lucide-react';
import CreatePostForm from './components/CreatePostForm';
import DetectionGallery from './components/DetectionGallery';
import MapExplorer from './components/MapExplorer';

function App() {
  const [activeTab, setActiveTab] = useState('create'); // 'create' | 'map' | 'detection'

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 pb-16">
      {/* Top Navbar */}
      <header className="sticky top-0 z-30 bg-white/90 backdrop-blur-md border-b border-gray-200/80 shadow-xs">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-blue-600 to-indigo-600 flex items-center justify-center text-white shadow-md shadow-indigo-200">
              <Database size={22} />
            </div>
            <div>
              <h1 className="text-xl font-extrabold text-transparent bg-clip-text bg-gradient-to-r from-blue-600 to-indigo-600">
                Lost & Found AI System
              </h1>
              <p className="text-xs text-gray-500 font-medium">Hệ thống tìm kiếm đồ thất lạc & Nhận diện vật thể bằng Grounding DINO + CLIP</p>
            </div>
          </div>

          {/* Navigation Tabs */}
          <nav className="flex items-center gap-1.5 p-1 bg-gray-100 rounded-2xl">
            <button
              onClick={() => setActiveTab('create')}
              className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs sm:text-sm font-bold transition-all cursor-pointer ${
                activeTab === 'create'
                  ? 'bg-white text-indigo-600 shadow-sm'
                  : 'text-gray-600 hover:text-gray-900 hover:bg-gray-200/60'
              }`}
            >
              <PlusCircle size={16} />
              1. Đăng Tin Mới (Mất / Nhặt)
            </button>

            <button
              onClick={() => setActiveTab('map')}
              className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs sm:text-sm font-bold transition-all cursor-pointer ${
                activeTab === 'map'
                  ? 'bg-white text-indigo-600 shadow-sm'
                  : 'text-gray-600 hover:text-gray-900 hover:bg-gray-200/60'
              }`}
            >
              <MapPin size={16} />
              2. Bản Đồ & Đối Chiếu Lộ Trình
            </button>

            <button
              onClick={() => setActiveTab('detection')}
              className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs sm:text-sm font-bold transition-all cursor-pointer ${
                activeTab === 'detection'
                  ? 'bg-white text-indigo-600 shadow-sm'
                  : 'text-gray-600 hover:text-gray-900 hover:bg-gray-200/60'
              }`}
            >
              <Sparkles size={16} />
              3. Kho Bài Đăng & Tìm Kiếm AI
            </button>
          </nav>
        </div>
      </header>

      {/* Main Content Area */}
      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 mt-6">
        {activeTab === 'create' && (
          <CreatePostForm onNavigateToDetection={() => setActiveTab('detection')} />
        )}

        {activeTab === 'map' && (
          <MapExplorer />
        )}

        {activeTab === 'detection' && (
          <DetectionGallery />
        )}
      </main>
    </div>
  );
}

export default App;
