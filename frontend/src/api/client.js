import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api';
export const AUTH_TOKEN_KEY = 'timlai_access_token';
export const AUTH_UNAUTHORIZED_EVENT = 'timlai:auth-unauthorized';

const FIELD_LABELS_VI = {
  title: 'Tiêu đề',
  description: 'Mô tả',
  full_name: 'Họ và tên',
  email: 'Email',
  phone: 'Số điện thoại',
  password: 'Mật khẩu',
  current_password: 'Mật khẩu hiện tại',
  new_password: 'Mật khẩu mới',
  category_id: 'Danh mục',
  location_name: 'Địa điểm',
  details: 'Chi tiết',
  verification_note: 'Ghi chú xác minh',
  files: 'Ảnh tải lên',
};

export const extractApiErrorMessage = (err, fallback = 'Đã có lỗi xảy ra. Vui lòng thử lại.') => {
  if (!err) return fallback;
  if (typeof err === 'string' && err.trim()) return err.trim();
  if (!err.response) {
    return 'Không thể kết nối máy chủ. Vui lòng kiểm tra kết nối mạng và thử lại.';
  }
  const detail = err.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) {
    return detail.trim();
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const parts = detail
      .map((item) => {
        if (typeof item === 'string') return item.trim();
        if (!item || typeof item !== 'object') return '';
        const msg = typeof item.msg === 'string' ? item.msg.trim() : '';
        const loc = Array.isArray(item.loc)
          ? item.loc.filter((seg) => seg !== 'body' && seg !== 'query' && seg !== 'path')
          : [];
        const rawField = loc.length > 0 ? String(loc[loc.length - 1]) : '';
        const fieldLabel = FIELD_LABELS_VI[rawField] || rawField;
        if (fieldLabel && msg) return `${fieldLabel}: ${msg}`;
        return msg || fieldLabel;
      })
      .filter(Boolean);
    if (parts.length > 0) return parts.join(' • ');
  }
  if (detail && typeof detail === 'object' && typeof detail.message === 'string') {
    return detail.message.trim() || fallback;
  }
  return fallback;
};

const api = axios.create({
  baseURL: API_BASE_URL,
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem(AUTH_TOKEN_KEY);
  config._sentAuthToken = token || null;
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status;
    const sentToken = error?.config?._sentAuthToken || null;
    const currentToken = localStorage.getItem(AUTH_TOKEN_KEY);
    if (status === 401 && sentToken && currentToken && sentToken === currentToken) {
      localStorage.removeItem(AUTH_TOKEN_KEY);
      if (typeof window !== 'undefined') {
        window.dispatchEvent(new Event(AUTH_UNAUTHORIZED_EVENT));
      }
    }
    return Promise.reject(error);
  }
);

// ============================================================================
// Authentication & User Profile APIs
// ============================================================================
export const registerUser = async (payload) => {
  const { data } = await api.post('/auth/register', payload);
  return data;
};

export const loginUser = async (payload) => {
  const { data } = await api.post('/auth/login', payload);
  return data;
};

export const getCurrentUser = async () => {
  const { data } = await api.get('/auth/me');
  return data;
};

export const updateProfile = async (payload) => {
  const { data } = await api.patch('/auth/me', payload);
  return data;
};

export const changePassword = async (payload) => {
  const { data } = await api.post('/auth/change-password', payload);
  return data;
};

// ============================================================================
// Categories APIs
// ============================================================================
export const getCategories = async () => {
  const { data } = await api.get('/categories');
  return data;
};

export const createCategory = async (payload) => {
  const { data } = await api.post('/categories', payload);
  return data;
};

export const updateCategory = async (categoryId, payload) => {
  const { data } = await api.patch(`/categories/${categoryId}`, payload);
  return data;
};

export const deleteCategory = async (categoryId) => {
  const { data } = await api.delete(`/categories/${categoryId}`);
  return data;
};

// ============================================================================
// Posts CRUD & Route Matching APIs
// ============================================================================
export const listPosts = async (params = {}) => {
  const { data } = await api.get('/posts', { params });
  return data;
};

export const listMyPosts = async (params = {}) => {
  const { data } = await api.get('/posts/me', { params });
  return data;
};

export const getPostDetail = async (postId) => {
  const { data } = await api.get(`/posts/${postId}`);
  return data;
};

export const createPost = async (formData, { runAsync = false, runMatching = true } = {}) => {
  const { data } = await api.post('/posts', formData, {
    params: { run_async: runAsync, run_matching: runMatching },
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return data;
};

export const updatePost = async (postId, payload) => {
  const { data } = await api.patch(`/posts/${postId}`, payload);
  return data;
};

export const updatePostStatus = async (postId, status) => {
  const { data } = await api.patch(`/posts/${postId}/status`, { status });
  return data;
};

export const updatePostLocation = async (postId, payload) => {
  const { data } = await api.put(`/posts/${postId}/location`, payload);
  return data;
};

export const deletePost = async (postId) => {
  const { data } = await api.delete(`/posts/${postId}`);
  return data;
};

export const reportPost = async (postId, payload) => {
  const { data } = await api.post(`/posts/${postId}/report`, payload);
  return data;
};

export const getMapPosts = async (params = {}) => {
  const { data } = await api.get('/posts/map', { params });
  return data;
};

export const getPostRouteMatches = async (postId, params = {}) => {
  const { data } = await api.get(`/posts/${postId}/route-matches`, { params });
  return data;
};

// ============================================================================
// Card OCR APIs (Giấy tờ tùy thân / Thẻ SV / Thẻ ngân hàng)
// ============================================================================
export const extractCardOCR = async (file, { title, description } = {}) => {
  const formData = new FormData();
  formData.append('file', file);
  if (title) formData.append('title', title);
  if (description) formData.append('description', description);
  const { data } = await api.post('/ocr/extract-card', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return data;
};

export const getPostCardOCR = async (postId) => {
  const { data } = await api.get(`/ocr/posts/${postId}`);
  return data;
};

export const updatePostCardOCR = async (postId, ocrId, payload) => {
  const { data } = await api.patch(`/ocr/posts/${postId}/records/${ocrId}`, payload);
  return data;
};

// ============================================================================
// AI Matching & Two-Sided Handover Confirmation APIs
// ============================================================================
export const getPostMatches = async (postId, params = {}) => {
  const { data } = await api.get(`/matching/post/${postId}`, { params });
  return data;
};

export const triggerPostMatching = async (postId, params = {}) => {
  const { data } = await api.post(`/matching/post/${postId}`, null, { params });
  return data;
};

export const triggerPostDetection = async (
  postId,
  { runAsync = true, forceReprocess = true } = {}
) => {
  const { data } = await api.post(`/detection/process-post/${postId}`, null, {
    params: { run_async: runAsync, force_reprocess: forceReprocess },
  });
  return data;
};

export const getMyMatches = async (params = {}) => {
  const { data } = await api.get('/matching/my-matches', { params });
  return data;
};

export const confirmMatch = async (matchId, verificationNote = null) => {
  const payload = verificationNote ? { verification_note: verificationNote } : {};
  const { data } = await api.post(`/matching/${matchId}/confirm`, payload);
  return data;
};

export const rejectMatch = async (matchId) => {
  const { data } = await api.post(`/matching/${matchId}/reject`);
  return data;
};

export const resolveMatch = async (matchId) => {
  const { data } = await api.post(`/matching/${matchId}/resolve`);
  return data;
};

export const getMatchingStats = async () => {
  const { data } = await api.get('/matching/stats');
  return data;
};

// ============================================================================
// Admin & Moderation APIs
// ============================================================================
export const getAdminOverview = async (days = 30) => {
  const { data } = await api.get('/admin/overview', { params: { days } });
  return data;
};

export const downloadAdminPostsCsv = async () => {
  const response = await api.get('/admin/export/posts.csv', { responseType: 'blob' });
  const blobUrl = window.URL.createObjectURL(new Blob([response.data]));
  const link = document.createElement('a');
  link.href = blobUrl;
  link.setAttribute('download', 'timlai_posts_report.csv');
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(blobUrl);
};

export const getAdminReports = async (params = {}) => {
  const { data } = await api.get('/admin/reports', { params });
  return data;
};

export const reviewAdminReport = async (reportId, action) => {
  const { data } = await api.patch(`/admin/reports/${reportId}`, { action });
  return data;
};

export const bulkUpdatePostStatus = async (postIds, status) => {
  const { data } = await api.post('/admin/posts/bulk-status', { post_ids: postIds, status });
  return data;
};

export const getAdminUsers = async (params = {}) => {
  const { data } = await api.get('/admin/users', { params });
  return data;
};

export const updateAdminUser = async (userId, payload) => {
  const { data } = await api.patch(`/admin/users/${userId}`, payload);
  return data;
};

export const getAdminCategories = async () => {
  const { data } = await api.get('/admin/categories');
  return data;
};

// ============================================================================
// Geolocation & Nominatim Reverse Geocoding Utilities
// ============================================================================
export const DEFAULT_MAP_CENTER = {
  latitude: 21.0045,
  longitude: 105.8431,
  label: 'ĐH Bách Khoa Hà Nội',
};

export const getCurrentDevicePosition = () =>
  new Promise((resolve) => {
    if (typeof navigator === 'undefined' || !navigator.geolocation) {
      resolve({
        latitude: DEFAULT_MAP_CENTER.latitude,
        longitude: DEFAULT_MAP_CENTER.longitude,
        isFallback: true,
        reason: 'Trình duyệt không hỗ trợ Geolocation API.',
      });
      return;
    }

    navigator.geolocation.getCurrentPosition(
      (position) => {
        resolve({
          latitude: Number(position.coords.latitude.toFixed(6)),
          longitude: Number(position.coords.longitude.toFixed(6)),
          accuracy: position.coords.accuracy,
          isFallback: false,
        });
      },
      (err) => {
        resolve({
          latitude: DEFAULT_MAP_CENTER.latitude,
          longitude: DEFAULT_MAP_CENTER.longitude,
          isFallback: true,
          reason: err?.message || 'Người dùng từ chối cấp quyền vị trí GPS.',
        });
      },
      { enableHighAccuracy: true, timeout: 8000, maximumAge: 60000 }
    );
  });

export const reverseGeocode = async (latitude, longitude, signal = undefined) => {
  try {
    const response = await axios.get('https://nominatim.openstreetmap.org/reverse', {
      params: {
        format: 'jsonv2',
        lat: latitude,
        lon: longitude,
        'accept-language': 'vi',
        addressdetails: 1,
      },
      signal,
      timeout: 6000,
    });

    const data = response.data || {};
    const addr = data.address || {};
    const poi =
      data.name ||
      addr.amenity ||
      addr.building ||
      addr.university ||
      addr.school ||
      addr.shop ||
      addr.office ||
      '';
    const roadPart = [addr.house_number, addr.road].filter(Boolean).join(' ');
    const wardPart = addr.suburb || addr.quarter || addr.neighbourhood || addr.village || '';
    const districtPart =
      addr.city_district || addr.district || addr.county || addr.town || '';
    const cityPart = addr.city || addr.state || addr.province || '';

    const parts = [];
    if (poi && poi !== roadPart) parts.push(poi);
    if (roadPart) parts.push(roadPart);
    if (wardPart) parts.push(wardPart);
    if (districtPart) parts.push(districtPart);
    if (cityPart) parts.push(cityPart);

    const formatted =
      parts.length > 0
        ? parts.join(', ')
        : data.display_name || `${Number(latitude).toFixed(5)}, ${Number(longitude).toFixed(5)}`;

    return {
      addressText: formatted,
      rawDisplayName: data.display_name || formatted,
      address: addr,
    };
  } catch (err) {
    if (axios.isCancel?.(err) || err?.name === 'CanceledError') {
      return null;
    }
    return {
      addressText: `${Number(latitude).toFixed(5)}, ${Number(longitude).toFixed(5)}`,
      rawDisplayName: '',
      address: {},
      isFallback: true,
    };
  }
};

// ============================================================================
// Notifications APIs
// ============================================================================
export const NOTIFICATIONS_UPDATED_EVENT = 'timlai:notifications-updated';

export const emitNotificationsUpdated = () => {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent(NOTIFICATIONS_UPDATED_EVENT));
  }
};

export const listNotifications = async (params = {}) => {
  const { data } = await api.get('/notifications/', { params });
  return data;
};

export const getUnreadNotificationsCount = async () => {
  const { data } = await api.get('/notifications/unread-count');
  return data;
};

export const markNotificationRead = async (notificationId) => {
  const { data } = await api.patch(`/notifications/${notificationId}/read`);
  emitNotificationsUpdated();
  return data;
};

export const markAllNotificationsRead = async () => {
  const { data } = await api.post('/notifications/read-all');
  emitNotificationsUpdated();
  return data;
};

export default api;
