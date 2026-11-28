import React, { useState, useEffect, useRef } from 'react';
import { UploadCloud, X, MapPin, Calendar, Type, AlignLeft, Sparkles, ArrowRight } from 'lucide-react';
import { getCategories, createPost } from '../api';
import MapPicker from './MapPicker';

const CreatePostForm = ({ onNavigateToDetection }) => {
  const [categories, setCategories] = useState([]);
  const [formData, setFormData] = useState({
    post_type: 'lost',
    category_id: '',
    title: '',
    description: '',
    location_name: '',
    event_time: '',
  });
  const [routePoints, setRoutePoints] = useState([]);
  const [radiusMeters, setRadiusMeters] = useState(300);
  const [files, setFiles] = useState([]);
  const [previews, setPreviews] = useState([]);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState('');
  const [lastCreatedPost, setLastCreatedPost] = useState(null);
  const fileInputRef = useRef(null);


  useEffect(() => {
    const fetchCategories = async () => {
      try {
        const data = await getCategories();
        setCategories(data);
        if (data.length > 0) {
          setFormData(prev => ({ ...prev, category_id: data[0].id }));
        }
      } catch (error) {
        console.error('Lỗi khi lấy danh mục:', error);
      }
    };
    fetchCategories();
  }, []);

  const handleChange = (e) => {
    const { name, value } = e.target;
    setFormData(prev => ({ ...prev, [name]: value }));
    if (name === 'post_type' && value === 'found' && routePoints.length > 1) {
      setRoutePoints(prev => prev.slice(0, 1));
    }
  };

  const handleFileChange = (e) => {
    const selectedFiles = Array.from(e.target.files);
    addFiles(selectedFiles);
  };

  const addFiles = (selectedFiles) => {
    const validFiles = selectedFiles.filter(file => file.type.startsWith('image/'));
    setFiles(prev => [...prev, ...validFiles]);
    
    // Create preview URLs
    const newPreviews = validFiles.map(file => URL.createObjectURL(file));
    setPreviews(prev => [...prev, ...newPreviews]);
  };

  const removeFile = (index) => {
    setFiles(prev => prev.filter((_, i) => i !== index));
    setPreviews(prev => {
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
      setMessage('Vui lòng chọn ít nhất 1 ảnh.');
      return;
    }
    
    setLoading(true);
    setMessage('');

    try {
      const submitData = new FormData();
      submitData.append('post_type', formData.post_type);
      submitData.append('category_id', formData.category_id);
      submitData.append('title', formData.title);
      if (formData.description) submitData.append('description', formData.description);
      if (formData.location_name) submitData.append('location_name', formData.location_name);
      if (routePoints.length > 0) {
        submitData.append('latitude', String(routePoints[0].latitude));
        submitData.append('longitude', String(routePoints[0].longitude));
        submitData.append('radius_meters', String(radiusMeters));
        submitData.append('route_points', JSON.stringify(routePoints));
      }
      
      // format datetime for postgres
      if (formData.event_time) {
        const isoDate = new Date(formData.event_time).toISOString();
        submitData.append('event_time', isoDate);
      }

      files.forEach(file => {
        submitData.append('files', file);
      });

      const response = await createPost(submitData);
      const pipeline = response.pipeline_results || [];
      const totalObjects = pipeline.reduce((acc, r) => acc + (r.detected_count || 0), 0);
      const totalEmbedded = pipeline.reduce((acc, r) => acc + (r.embedding?.embedded || 0), 0);

      setMessage(
        `✅ Đã lưu bài đăng, cắt ${totalObjects} vật thể và lưu ${totalEmbedded} vector CLIP 512 chiều thành công!`
      );
      setLastCreatedPost(response);
      
      // Reset form
      setFormData(prev => ({ ...prev, title: '', description: '', location_name: '', event_time: '' }));
      setRoutePoints([]);
      setRadiusMeters(300);
      setFiles([]);
      setPreviews([]);
    } catch (error) {
      console.error(error);
      setMessage(`❌ Lỗi: ${error.response?.data?.detail || error.message}`);
    } finally {
      setLoading(false);
    }
  };

  const detectedObjectsList = (lastCreatedPost?.pipeline_results || []).flatMap(
    (item) => item.objects || []
  );

  return (
    <div className="max-w-3xl mx-auto p-6 bg-white rounded-2xl shadow-xl border border-gray-100 my-6">
      <h2 className="text-3xl font-bold text-gray-800 mb-8 text-center bg-clip-text text-transparent bg-gradient-to-r from-blue-600 to-indigo-600">
        Đăng Tin Đồ Vật
      </h2>

      {message && (
        <div className={`p-4 mb-6 rounded-2xl font-medium space-y-3 ${message.includes('✅') ? 'bg-emerald-50 text-emerald-800 border border-emerald-200' : 'bg-red-50 text-red-700 border border-red-200'}`}>
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <span>{message}</span>
            {lastCreatedPost && onNavigateToDetection && (
              <button
                type="button"
                onClick={onNavigateToDetection}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold rounded-xl shadow-xs transition-all flex-shrink-0"
              >
                <Sparkles size={14} />
                Xem kết quả AI Crop
                <ArrowRight size={14} />
              </button>
            )}
          </div>

          {detectedObjectsList.length > 0 && (
            <div className="pt-2 border-t border-emerald-200/80 flex flex-wrap gap-3">
              {detectedObjectsList.map((obj, idx) => (
                <div
                  key={obj.id || idx}
                  className="bg-white rounded-xl p-2.5 border border-emerald-200 flex items-center gap-3 text-xs text-gray-800 shadow-2xs"
                >
                  {obj.crop_image_url && (
                    <img
                      src={obj.crop_image_url}
                      alt={obj.label}
                      className="w-12 h-12 rounded-lg object-cover border border-gray-200"
                    />
                  )}
                  <div>
                    <p className="font-extrabold uppercase text-gray-900">
                      {obj.label} ({Math.round((obj.confidence || 0) * 100)}%)
                    </p>
                    <p className="text-[11px] font-bold text-purple-700 mt-0.5">
                      {obj.has_embedding ? '✓ Đã lưu Vector CLIP 512 chiều' : '⏳ Chưa có vector'}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-6">
        
        {/* Loại bài đăng */}
        <div className="flex gap-4 p-1 bg-gray-100 rounded-xl w-full max-w-sm mx-auto">
          <label className={`flex-1 text-center py-2 rounded-lg cursor-pointer transition-all ${formData.post_type === 'lost' ? 'bg-white shadow-sm font-bold text-red-500' : 'text-gray-500 hover:bg-gray-200'}`}>
            <input type="radio" name="post_type" value="lost" checked={formData.post_type === 'lost'} onChange={handleChange} className="hidden" />
            Tôi bị mất đồ
          </label>
          <label className={`flex-1 text-center py-2 rounded-lg cursor-pointer transition-all ${formData.post_type === 'found' ? 'bg-white shadow-sm font-bold text-green-500' : 'text-gray-500 hover:bg-gray-200'}`}>
            <input type="radio" name="post_type" value="found" checked={formData.post_type === 'found'} onChange={handleChange} className="hidden" />
            Tôi nhặt được
          </label>
        </div>

        {/* Thông tin cơ bản */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="space-y-2">
            <label className="text-sm font-semibold text-gray-700 flex items-center gap-2">
              <Type size={16} className="text-gray-400" /> Tiêu đề
            </label>
            <input 
              required type="text" name="title" value={formData.title} onChange={handleChange}
              placeholder="VD: Rơi ví da màu đen..."
              className="w-full px-4 py-3 rounded-xl border border-gray-200 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 outline-none transition-all"
            />
          </div>
          
          <div className="space-y-2">
            <label className="text-sm font-semibold text-gray-700 flex items-center gap-2">
              Danh mục
            </label>
            <select 
              required name="category_id" value={formData.category_id} onChange={handleChange}
              className="w-full px-4 py-3 rounded-xl border border-gray-200 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 outline-none transition-all bg-white"
            >
              {categories.map(cat => (
                <option key={cat.id} value={cat.id}>{cat.name_vi || cat.name}</option>
              ))}
            </select>
          </div>
        </div>

        <div className="space-y-2">
          <label className="text-sm font-semibold text-gray-700 flex items-center gap-2">
            <AlignLeft size={16} className="text-gray-400" /> Mô tả chi tiết
          </label>
          <textarea 
            name="description" value={formData.description} onChange={handleChange} rows="3"
            placeholder="Mô tả đặc điểm nhận dạng, các giấy tờ bên trong..."
            className="w-full px-4 py-3 rounded-xl border border-gray-200 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 outline-none transition-all resize-none"
          ></textarea>
        </div>

        {/* Địa điểm & Thời gian */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="space-y-2">
            <label className="text-sm font-semibold text-gray-700 flex items-center gap-2">
              <MapPin size={16} className="text-gray-400" /> Địa điểm (Tự động điền khi chấm trên bản đồ hoặc tự gõ)
            </label>
            <input 
              type="text" name="location_name" value={formData.location_name} onChange={handleChange}
              placeholder="VD: Cổng trường ĐH Bách Khoa..."
              className="w-full px-4 py-3 rounded-xl border border-gray-200 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 outline-none transition-all"
            />
          </div>
          
          <div className="space-y-2">
            <label className="text-sm font-semibold text-gray-700 flex items-center gap-2">
              <Calendar size={16} className="text-gray-400" /> Thời gian
            </label>
            <input 
              type="datetime-local" name="event_time" value={formData.event_time} onChange={handleChange}
              className="w-full px-4 py-3 rounded-xl border border-gray-200 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-200 outline-none transition-all bg-white text-gray-700"
            />
          </div>
        </div>

        {/* Bản đồ chọn điểm / lộ trình thất lạc (MapPicker) */}
        <MapPicker
          postType={formData.post_type}
          routePoints={routePoints}
          radiusMeters={radiusMeters}
          onChangeRoutePoints={setRoutePoints}
          onChangeRadiusMeters={setRadiusMeters}
          onAddressResolved={(resolvedText) =>
            setFormData((prev) => ({ ...prev, location_name: resolvedText }))
          }
        />

        {/* Kéo thả ảnh */}
        <div className="space-y-2">
          <label className="text-sm font-semibold text-gray-700 flex items-center gap-2">
            Hình ảnh đính kèm (Bắt buộc)
          </label>
          <div 
            onDragOver={handleDragOver} onDrop={handleDrop} onClick={() => fileInputRef.current.click()}
            className="border-2 border-dashed border-indigo-200 rounded-2xl p-10 flex flex-col items-center justify-center bg-indigo-50/50 hover:bg-indigo-50 cursor-pointer transition-colors group"
          >
            <div className="p-4 bg-indigo-100 text-indigo-500 rounded-full mb-3 group-hover:scale-110 transition-transform">
              <UploadCloud size={32} />
            </div>
            <p className="text-gray-600 font-medium">Kéo thả ảnh vào đây, hoặc click để chọn</p>
            <p className="text-xs text-gray-400 mt-1">Hỗ trợ JPG, PNG, WEBP (Nhiều file)</p>
            <input 
              type="file" multiple accept="image/*" className="hidden"
              ref={fileInputRef} onChange={handleFileChange}
            />
          </div>
          
          {/* Previews */}
          {previews.length > 0 && (
            <div className="flex gap-4 mt-4 overflow-x-auto pb-2">
              {previews.map((src, index) => (
                <div key={index} className="relative group flex-shrink-0 w-24 h-24 rounded-xl overflow-hidden border border-gray-200">
                  <img src={src} alt="preview" className="w-full h-full object-cover" />
                  <button 
                    type="button" onClick={(e) => { e.stopPropagation(); removeFile(index); }}
                    className="absolute top-1 right-1 bg-red-500 text-white p-1 rounded-full opacity-0 group-hover:opacity-100 transition-opacity"
                  >
                    <X size={14} />
                  </button>
                  {index === 0 && (
                     <div className="absolute bottom-0 left-0 right-0 bg-black/60 text-white text-[10px] font-bold text-center py-1">
                       ẢNH CHÍNH
                     </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <button 
          type="submit" disabled={loading}
          className="w-full bg-indigo-600 hover:bg-indigo-700 text-white font-bold py-4 rounded-xl shadow-lg shadow-indigo-200 transition-all active:scale-[0.98] flex items-center justify-center gap-2 disabled:opacity-70"
        >
          {loading ? (
            <>
              <span className="w-5 h-5 border-2 border-white border-t-transparent rounded-full animate-spin"></span>
              <span>Đang lưu bài, nhận diện vật thể & tạo vector 512 chiều...</span>
            </>
          ) : 'Đăng Tin Ngay'}
        </button>
      </form>
    </div>
  );
};

export default CreatePostForm;
