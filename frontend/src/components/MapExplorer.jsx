import React, { useCallback, useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import {
  MapPin,
  Navigation,
  Route,
  Search,
  Filter,
  CheckCircle2,
  Edit3,
  X,
  RefreshCw,
  Compass,
  Layers,
} from 'lucide-react';
import {
  DEFAULT_MAP_CENTER,
  getCategories,
  getCurrentDevicePosition,
  getMapPosts,
  getPostRouteMatches,
  updatePostLocation,
} from '../api';
import { setupVietnamMapLayers } from '../utils/leafletVietnamMap';
import MapPicker from './MapPicker';

const createOverviewMarkerIcon = (postType, isSelected = false, hasRoute = false) => {
  const isFound = postType === 'found';
  const bg = isFound ? '#16a34a' : '#dc2626';
  const ring = isSelected
    ? '0 0 0 6px rgba(79, 70, 229, 0.35), 0 6px 14px rgba(0,0,0,0.35)'
    : isFound
      ? '0 0 0 4px rgba(22, 163, 74, 0.25), 0 3px 8px rgba(0,0,0,0.25)'
      : '0 0 0 4px rgba(220, 38, 38, 0.25), 0 3px 8px rgba(0,0,0,0.25)';
  const size = isSelected ? 34 : 28;
  const badge = hasRoute ? '⤳' : '●';

  return L.divIcon({
    className: 'overview-post-marker',
    html: `
      <div style="
        width: ${size}px;
        height: ${size}px;
        border-radius: 9999px;
        background: ${bg};
        color: #ffffff;
        font-weight: 800;
        font-size: ${isSelected ? 15 : 13}px;
        display: flex;
        align-items: center;
        justify-content: center;
        border: ${isSelected ? '3px solid #fef08a' : '2.5px solid #ffffff'};
        box-shadow: ${ring};
        transition: transform 0.15s ease;
      ">${badge}</div>
    `,
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
  });
};

const createRouteStepIcon = (order, postType) => {
  const isFound = postType === 'found';
  const bg = isFound ? '#16a34a' : '#dc2626';
  return L.divIcon({
    className: 'detail-route-step-marker',
    html: `
      <div style="
        width: 26px;
        height: 26px;
        border-radius: 9999px;
        background: ${bg};
        color: #ffffff;
        font-weight: 800;
        font-size: 12px;
        display: flex;
        align-items: center;
        justify-content: center;
        border: 2px solid #ffffff;
        box-shadow: 0 2px 8px rgba(0,0,0,0.3);
      ">${order}</div>
    `,
    iconSize: [26, 26],
    iconAnchor: [13, 13],
  });
};

const createViewerGpsIcon = () =>
  L.divIcon({
    className: 'viewer-gps-marker',
    html: `
      <div style="
        width: 18px;
        height: 18px;
        border-radius: 9999px;
        background: #2563eb;
        border: 3px solid #ffffff;
        box-shadow: 0 0 0 5px rgba(37, 99, 235, 0.3), 0 2px 6px rgba(0,0,0,0.3);
      "></div>
    `,
    iconSize: [18, 18],
    iconAnchor: [9, 9],
  });

const MapExplorer = () => {
  const [categories, setCategories] = useState([]);
  const [posts, setPosts] = useState([]);
  const [loading, setLoading] = useState(false);

  // Bộ lọc bản đồ tổng
  const [typeFilter, setTypeFilter] = useState('all'); // 'all' | 'lost' | 'found'
  const [categoryFilter, setCategoryFilter] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [includeNoCoords, setIncludeNoCoords] = useState(false);

  // Bài đăng đang được click chọn trên bản đồ
  const [selectedPost, setSelectedPost] = useState(null);
  const [routeMatchData, setRouteMatchData] = useState(null);
  const [loadingMatches, setLoadingMatches] = useState(false);
  const [includeOutOfRadius, setIncludeOutOfRadius] = useState(false);
  const [highlightedCandidate, setHighlightedCandidate] = useState(null);

  // Modal chỉnh sửa / gắn tọa độ & lộ trình cho bài đăng
  const [editingPost, setEditingPost] = useState(null);
  const [editRoutePoints, setEditRoutePoints] = useState([]);
  const [editRadiusMeters, setEditRadiusMeters] = useState(300);
  const [editAddressText, setEditAddressText] = useState('');
  const [savingLocation, setSavingLocation] = useState(false);

  const mapContainerRef = useRef(null);
  const mapInstanceRef = useRef(null);
  const markersLayerRef = useRef(null);
  const detailOverlayLayerRef = useRef(null);
  const viewerMarkerRef = useRef(null);

  const loadPostMatches = useCallback(async (postId, showOut = false) => {
    if (!postId) return;
    setLoadingMatches(true);
    try {
      const data = await getPostRouteMatches(postId, {
        include_out_of_radius: showOut,
      });
      setRouteMatchData(data);
    } catch (err) {
      console.error('Lỗi khi đối chiếu lộ trình:', err);
      setRouteMatchData(null);
    } finally {
      setLoadingMatches(false);
    }
  }, []);

  const handleSelectPost = useCallback(
    (post, panTo = true) => {
      setSelectedPost(post);
      setHighlightedCandidate(null);
      if (post && post.latitude != null && post.longitude != null) {
        if (panTo && mapInstanceRef.current) {
          mapInstanceRef.current.setView([post.latitude, post.longitude], 16);
        }
        loadPostMatches(post.id, includeOutOfRadius);
      } else {
        setRouteMatchData(null);
      }
    },
    [includeOutOfRadius, loadPostMatches]
  );

  const fetchMapData = useCallback(
    async (opts = {}) => {
      const tFilter = opts.typeFilter ?? typeFilter;
      const cFilter = opts.categoryFilter ?? categoryFilter;
      const sQuery = opts.searchQuery ?? searchQuery;
      const incNoCoords = opts.includeNoCoords ?? includeNoCoords;

      setLoading(true);
      try {
        const params = {
          include_without_coords: incNoCoords,
        };
        if (tFilter !== 'all') params.post_type = tFilter;
        if (cFilter) params.category_id = cFilter;
        if (sQuery.trim()) params.search = sQuery.trim();

        const data = await getMapPosts(params);
        const list = data.items || [];
        setPosts(list);
      } catch (err) {
        console.error('Lỗi tải dữ liệu bản đồ:', err);
      } finally {
        setLoading(false);
      }
    },
    [typeFilter, categoryFilter, searchQuery, includeNoCoords]
  );

  // Khởi tạo bản đồ Leaflet + lấy GPS 1 lần duy nhất + tải danh mục & bài đăng
  useEffect(() => {
    getCategories()
      .then((cats) => setCategories(cats || []))
      .catch(() => null);

    getMapPosts({ include_without_coords: false })
      .then((data) => setPosts(data.items || []))
      .catch(() => null);

    if (!mapContainerRef.current || mapInstanceRef.current) return;

    const map = L.map(mapContainerRef.current, {
      center: [DEFAULT_MAP_CENTER.latitude, DEFAULT_MAP_CENTER.longitude],
      zoom: 15,
    });

    setupVietnamMapLayers(map);

    markersLayerRef.current = L.layerGroup().addTo(map);
    detailOverlayLayerRef.current = L.layerGroup().addTo(map);
    mapInstanceRef.current = map;

    let mounted = true;
    getCurrentDevicePosition().then((pos) => {
      if (!mounted || !mapInstanceRef.current) return;
      mapInstanceRef.current.setView([pos.latitude, pos.longitude], 15);
      if (!pos.isFallback) {
        viewerMarkerRef.current = L.marker([pos.latitude, pos.longitude], {
          icon: createViewerGpsIcon(),
        })
          .addTo(mapInstanceRef.current)
          .bindTooltip('Vị trí GPS hiện tại của bạn', { direction: 'top' });
      }
    });

    return () => {
      mounted = false;
      map.remove();
      mapInstanceRef.current = null;
    };
  }, []);

  // Vẽ 1 Marker đại diện duy nhất cho mỗi bài đăng trên Bản đồ tổng
  useEffect(() => {
    const layer = markersLayerRef.current;
    if (!layer) return;

    layer.clearLayers();

    posts.forEach((post) => {
      if (post.latitude == null || post.longitude == null) return;
      const isSelected = selectedPost?.id === post.id;
      const hasMultiRoute = Array.isArray(post.route_points) && post.route_points.length > 1;

      const marker = L.marker([post.latitude, post.longitude], {
        icon: createOverviewMarkerIcon(post.post_type, isSelected, hasMultiRoute),
        zIndexOffset: isSelected ? 1000 : 0,
      });

      const typeLabel = post.post_type === 'found' ? 'NHẶT ĐƯỢC' : 'MẤT ĐỒ';
      const routeInfo = hasMultiRoute
        ? `Lộ trình ${post.route_points.length} điểm mốc`
        : `Bán kính ${post.radius_meters || 300}m`;

      marker.bindTooltip(
        `<div style="font-size:12px"><b>[${typeLabel}] ${post.title}</b><br/>${routeInfo}</div>`,
        { direction: 'top' }
      );

      marker.on('click', () => {
        handleSelectPost(post, false);
      });

      marker.addTo(layer);
    });
  }, [posts, selectedPost, handleSelectPost]);

  // Khi click vào 1 Marker bài đăng: Vẽ Circle (nếu 1 điểm) hoặc Polyline 1->2->...->n (nếu nhiều điểm)
  useEffect(() => {
    const detailLayer = detailOverlayLayerRef.current;
    if (!detailLayer) return;

    detailLayer.clearLayers();

    if (!selectedPost || selectedPost.latitude == null || selectedPost.longitude == null) {
      return;
    }

    const isFound = selectedPost.post_type === 'found';
    const color = isFound ? '#16a34a' : '#dc2626';
    const pts =
      Array.isArray(selectedPost.route_points) && selectedPost.route_points.length > 0
        ? selectedPost.route_points
        : [{ order: 1, latitude: selectedPost.latitude, longitude: selectedPost.longitude }];
    const radius = Number(selectedPost.radius_meters) || 300;

    if (pts.length === 1) {
      L.circle([pts[0].latitude, pts[0].longitude], {
        radius,
        color,
        fillColor: color,
        fillOpacity: 0.14,
        weight: 2.5,
      }).addTo(detailLayer);
    } else {
      const latlngs = pts.map((p) => [p.latitude, p.longitude]);
      // Đường hành lang mờ thể hiện bề rộng hành lang rơi đồ dọc theo lộ trình
      L.polyline(latlngs, {
        color,
        weight: 18,
        opacity: 0.15,
        lineCap: 'round',
        lineJoin: 'round',
      }).addTo(detailLayer);

      // Đường gấp khúc chính nối các điểm mốc 1 -> 2 -> ... -> n
      L.polyline(latlngs, {
        color,
        weight: 4,
        opacity: 0.9,
        dashArray: '8, 6',
      }).addTo(detailLayer);

      pts.forEach((pt, idx) => {
        L.marker([pt.latitude, pt.longitude], {
          icon: createRouteStepIcon(pt.order || idx + 1, selectedPost.post_type),
        })
          .bindTooltip(
            `Mốc #${pt.order || idx + 1}${pt.note ? `: ${pt.note}` : ''}`,
            { direction: 'top' }
          )
          .addTo(detailLayer);
      });
    }

    // Nếu người dùng bấm xem đối chiếu 1 bài đối ứng trên bản đồ
    if (
      highlightedCandidate &&
      highlightedCandidate.latitude != null &&
      highlightedCandidate.longitude != null
    ) {
      const candColor = highlightedCandidate.post_type === 'found' ? '#16a34a' : '#dc2626';
      L.circleMarker([highlightedCandidate.latitude, highlightedCandidate.longitude], {
        radius: 12,
        color: '#4f46e5',
        fillColor: candColor,
        fillOpacity: 0.95,
        weight: 3,
      })
        .bindTooltip(`Bài đối ứng: ${highlightedCandidate.title}`, {
          permanent: true,
          direction: 'top',
        })
        .addTo(detailLayer);

      // Nếu bài đối ứng cũng là bài LOST có lộ trình nhiều điểm, vẽ luôn lộ trình của bài đó
      if (
        Array.isArray(highlightedCandidate.route_points) &&
        highlightedCandidate.route_points.length > 1
      ) {
        const cLatLngs = highlightedCandidate.route_points.map((p) => [
          p.latitude,
          p.longitude,
        ]);
        L.polyline(cLatLngs, {
          color: '#4f46e5',
          weight: 3.5,
          opacity: 0.85,
          dashArray: '4, 6',
        }).addTo(detailLayer);
      }
    }
  }, [selectedPost, highlightedCandidate]);

  const handleCenterMyGps = async () => {
    const pos = await getCurrentDevicePosition();
    if (mapInstanceRef.current) {
      mapInstanceRef.current.setView([pos.latitude, pos.longitude], 16);
      if (viewerMarkerRef.current) {
        viewerMarkerRef.current.remove();
      }
      viewerMarkerRef.current = L.marker([pos.latitude, pos.longitude], {
        icon: createViewerGpsIcon(),
      })
        .addTo(mapInstanceRef.current)
        .bindTooltip(
          pos.isFallback ? 'Tọa độ trung tâm mặc định' : 'Vị trí GPS hiện tại của bạn',
          { direction: 'top' }
        );
    }
  };

  const openEditLocationModal = (post) => {
    setEditingPost(post);
    const pts =
      Array.isArray(post.route_points) && post.route_points.length > 0
        ? post.route_points
        : post.latitude != null && post.longitude != null
          ? [{ order: 1, latitude: post.latitude, longitude: post.longitude }]
          : [];
    setEditRoutePoints(pts);
    setEditRadiusMeters(Number(post.radius_meters) || 300);
    setEditAddressText(post.location_name || '');
  };

  const handleSaveEditedLocation = async () => {
    if (!editingPost || editRoutePoints.length === 0) return;
    setSavingLocation(true);
    try {
      const updated = await updatePostLocation(editingPost.id, {
        location_name: editAddressText,
        address_text: editAddressText,
        latitude: editRoutePoints[0].latitude,
        longitude: editRoutePoints[0].longitude,
        radius_meters: editRadiusMeters,
        route_points: editRoutePoints,
      });

      const mergedPost = {
        ...editingPost,
        location_name: updated.location_name,
        address_text: updated.address_text,
        latitude: updated.latitude,
        longitude: updated.longitude,
        radius_meters: updated.radius_meters,
        route_points: updated.route_points,
      };

      setPosts((prev) => prev.map((p) => (p.id === mergedPost.id ? mergedPost : p)));
      setEditingPost(null);
      handleSelectPost(mergedPost, true);
    } catch (err) {
      console.error('Lỗi khi cập nhật tọa độ bài đăng:', err);
    } finally {
      setSavingLocation(false);
    }
  };

  const postsWithCoordsCount = posts.filter(
    (p) => p.latitude != null && p.longitude != null
  ).length;

  return (
    <div className="space-y-5">
      {/* Thanh Bộ Lọc & Chú Giải Bản Đồ Tổng */}
      <div className="bg-white rounded-2xl shadow-sm border border-gray-200/80 p-4 space-y-3">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-extrabold text-gray-900 flex items-center gap-2">
              <Compass size={20} className="text-indigo-600" />
              Bản Đồ Tổng & Đối Chiếu Lộ Trình Thất Lạc (Point-to-Segment)
            </h2>
            <p className="text-xs text-gray-500">
              Mỗi bài đăng hiển thị 1 Marker đại diện duy nhất. Click vào Marker để bung vòng tròn bán kính / đường gấp khúc lộ trình và tìm bài khớp vị trí.
            </p>
          </div>

          {/* Chú giải màu sắc Marker */}
          <div className="flex flex-wrap items-center gap-3 text-xs font-bold">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-red-50 text-red-700 border border-red-200">
              <span className="w-2.5 h-2.5 rounded-full bg-red-600 inline-block" />
              Đỏ: Tin mất đồ (LOST)
            </span>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-green-50 text-green-700 border border-green-200">
              <span className="w-2.5 h-2.5 rounded-full bg-green-600 inline-block" />
              Xanh lá: Tin nhặt được (FOUND)
            </span>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-blue-50 text-blue-700 border border-blue-200">
              <span className="w-2.5 h-2.5 rounded-full bg-blue-600 inline-block" />
              Xanh dương: Vị trí của tôi
            </span>
          </div>
        </div>

        {/* Bộ lọc Loại tin, Danh mục, Từ khóa */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-2.5 pt-2 border-t border-gray-100">
          <div className="lg:col-span-3 flex gap-1 p-1 bg-gray-100 rounded-xl">
            {[
              { key: 'all', label: 'Tất cả' },
              { key: 'lost', label: 'Mất đồ' },
              { key: 'found', label: 'Nhặt được' },
            ].map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => {
                  setTypeFilter(tab.key);
                  fetchMapData({ typeFilter: tab.key });
                }}
                className={`flex-1 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                  typeFilter === tab.key
                    ? 'bg-white text-indigo-600 shadow-2xs'
                    : 'text-gray-600 hover:text-gray-900'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <div className="lg:col-span-3">
            <div className="relative">
              <Filter
                size={14}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400"
              />
              <select
                value={categoryFilter}
                onChange={(e) => {
                  const val = e.target.value;
                  setCategoryFilter(val);
                  fetchMapData({ categoryFilter: val });
                }}
                className="w-full pl-8 pr-3 py-2 rounded-xl border border-gray-200 text-xs font-semibold bg-white outline-none focus:border-indigo-500"
              >
                <option value="">Tất cả danh mục đồ vật</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name_vi || c.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="lg:col-span-4 flex gap-1.5">
            <div className="relative flex-1">
              <Search
                size={14}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400"
              />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') fetchMapData();
                }}
                placeholder="Tìm theo tên đồ vật, tên đường..."
                className="w-full pl-8 pr-3 py-2 rounded-xl border border-gray-200 text-xs outline-none focus:border-indigo-500"
              />
            </div>
            <button
              type="button"
              onClick={() => fetchMapData()}
              className="px-3 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold cursor-pointer"
            >
              Lọc
            </button>
          </div>

          <div className="lg:col-span-2 flex items-center justify-end gap-1.5">
            <button
              type="button"
              onClick={handleCenterMyGps}
              className="inline-flex items-center gap-1 px-2.5 py-2 rounded-xl bg-blue-50 hover:bg-blue-100 text-blue-700 border border-blue-200 text-xs font-bold cursor-pointer"
              title="Đưa tâm bản đồ về vị trí GPS hiện tại của tôi"
            >
              <Navigation size={13} />
              Vị trí của tôi
            </button>
            <button
              type="button"
              onClick={() => fetchMapData()}
              className="p-2 rounded-xl bg-gray-100 hover:bg-gray-200 text-gray-700 cursor-pointer"
              title="Làm mới bản đồ"
            >
              <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs text-gray-600">
          <span>
            Đang hiển thị <b>{postsWithCoordsCount}</b> ghim bài đăng trên bản đồ
            {includeNoCoords && ` (Tổng ${posts.length} bài cả chưa có tọa độ)`}.
          </span>
          <label className="inline-flex items-center gap-1.5 cursor-pointer font-semibold text-indigo-700">
            <input
              type="checkbox"
              checked={includeNoCoords}
              onChange={(e) => {
                const checked = e.target.checked;
                setIncludeNoCoords(checked);
                fetchMapData({ includeNoCoords: checked });
              }}
              className="rounded accent-indigo-600"
            />
            Hiển thị cả bài đăng cũ chưa có tọa độ trong danh sách để gắn vị trí
          </label>
        </div>
      </div>

      {/* Khung chính: Bên trái Bản đồ tương tác (7 cột) - Bên phải Chi tiết & Đối chiếu lộ trình (5 cột) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Cột Bản Đồ Tổng */}
        <div className="lg:col-span-7 bg-white rounded-2xl shadow-sm border border-gray-200/80 overflow-hidden flex flex-col">
          <div ref={mapContainerRef} className="w-full h-[540px] bg-gray-100" />

          {/* Danh sách ngang chọn nhanh bài đăng */}
          <div className="p-3 bg-slate-50 border-t border-gray-200/80">
            <p className="text-xs font-bold text-gray-700 mb-2 flex items-center gap-1.5">
              <Layers size={14} className="text-indigo-600" />
              Danh sách bài đăng ({posts.length}): Click để xem phạm vi / lộ trình trên bản đồ
            </p>
            {posts.length === 0 ? (
              <p className="text-xs text-gray-500 py-2">
                Chưa có bài đăng nào có tọa độ GPS khớp bộ lọc. Bạn có thể đăng bài mới kèm bản đồ hoặc tích chọn &ldquo;Hiển thị cả bài đăng cũ chưa có tọa độ&rdquo; ở trên để gắn tọa độ cho bài cũ.
              </p>
            ) : (
              <div className="flex gap-2.5 overflow-x-auto pb-1.5">
                {posts.slice(0, 30).map((p) => {
                  const isSel = selectedPost?.id === p.id;
                  const hasCoords = p.latitude != null && p.longitude != null;
                  const ptsCount = Array.isArray(p.route_points) ? p.route_points.length : 0;
                  return (
                    <div
                      key={p.id}
                      onClick={() => handleSelectPost(p, true)}
                      className={`flex-shrink-0 w-60 p-2.5 rounded-xl border text-left transition-all cursor-pointer ${
                        isSel
                          ? 'bg-indigo-50/90 border-indigo-500 shadow-xs'
                          : 'bg-white hover:bg-gray-50 border-gray-200'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1 mb-1">
                        <span
                          className={`px-2 py-0.5 rounded-md text-[10px] font-extrabold uppercase ${
                            p.post_type === 'found'
                              ? 'bg-green-100 text-green-800'
                              : 'bg-red-100 text-red-800'
                          }`}
                        >
                          {p.post_type === 'found' ? 'Nhặt được' : 'Mất đồ'}
                        </span>
                        {hasCoords ? (
                          <span className="text-[10px] font-bold text-indigo-700 bg-indigo-50 px-1.5 py-0.5 rounded">
                            {ptsCount > 1 ? `Lộ trình ${ptsCount} điểm` : `Bán kính ${p.radius_meters || 300}m`}
                          </span>
                        ) : (
                          <span className="text-[10px] font-bold text-amber-700 bg-amber-50 px-1.5 py-0.5 rounded">
                            Chưa gắn GPS
                          </span>
                        )}
                      </div>
                      <p className="text-xs font-bold text-gray-900 truncate">{p.title}</p>
                      <p className="text-[11px] text-gray-500 truncate mt-0.5">
                        {p.location_name || 'Chưa rõ địa chỉ'}
                      </p>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Cột Chi Tiết Bài Đăng & Kết Quả Đối Chiếu Point-to-Segment */}
        <div className="lg:col-span-5 bg-white rounded-2xl shadow-sm border border-gray-200/80 p-4 flex flex-col max-h-[680px] overflow-y-auto">
          {!selectedPost ? (
            <div className="my-auto text-center py-12 px-4 space-y-3">
              <div className="w-12 h-12 rounded-2xl bg-indigo-50 text-indigo-600 flex items-center justify-center mx-auto">
                <MapPin size={24} />
              </div>
              <h3 className="text-sm font-bold text-gray-800">
                Chọn 1 Marker trên bản đồ hoặc bài đăng bên dưới
              </h3>
              <p className="text-xs text-gray-500 leading-relaxed">
                Khi bạn click vào 1 bài đăng, hệ thống sẽ vẽ vòng tròn bán kính (<code className="text-indigo-600">Circle</code>) hoặc đường nối lộ trình (<code className="text-indigo-600">Polyline 1 → 5</code>) và tự động chạy thuật toán chiếu vuông góc <b>Point-to-Segment</b> để tìm các bài đăng đối ứng nằm trong hành lang rơi đồ.
              </p>
            </div>
          ) : (
            <div className="space-y-4">
              {/* Thông tin bài đăng đang chọn */}
              <div className="p-3.5 rounded-2xl bg-slate-50 border border-gray-200 space-y-2.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span
                      className={`px-2.5 py-0.5 rounded-lg text-xs font-extrabold uppercase ${
                        selectedPost.post_type === 'found'
                          ? 'bg-green-600 text-white'
                          : 'bg-red-600 text-white'
                      }`}
                    >
                      {selectedPost.post_type === 'found' ? 'TIN NHẶT ĐƯỢC ĐỒ' : 'TIN MẤT ĐỒ'}
                    </span>
                    {selectedPost.category_name && (
                      <span className="px-2 py-0.5 rounded-lg text-xs font-bold bg-indigo-100 text-indigo-800">
                        {selectedPost.category_name}
                      </span>
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={() => openEditLocationModal(selectedPost)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white hover:bg-indigo-50 text-indigo-700 border border-indigo-200 text-xs font-bold cursor-pointer flex-shrink-0"
                  >
                    <Edit3 size={12} />
                    {selectedPost.latitude != null ? 'Sửa lộ trình' : 'Gắn tọa độ GPS'}
                  </button>
                </div>

                <div className="flex gap-3">
                  {selectedPost.primary_image_url && (
                    <img
                      src={selectedPost.primary_image_url}
                      alt={selectedPost.title}
                      className="w-16 h-16 rounded-xl object-cover border border-gray-200 flex-shrink-0"
                    />
                  )}
                  <div className="min-w-0 flex-1">
                    <h3 className="text-sm font-extrabold text-gray-900">{selectedPost.title}</h3>
                    {selectedPost.description && (
                      <p className="text-xs text-gray-600 line-clamp-2 mt-0.5">
                        {selectedPost.description}
                      </p>
                    )}
                    <p className="text-xs text-gray-700 font-medium mt-1 flex items-center gap-1">
                      <MapPin size={13} className="text-indigo-600 flex-shrink-0" />
                      <span className="truncate">
                        {selectedPost.location_name || 'Chưa nhập địa chỉ'}
                      </span>
                    </p>
                  </div>
                </div>

                {/* Chi tiết các điểm mốc trên lộ trình */}
                {selectedPost.latitude != null && selectedPost.longitude != null ? (
                  <div className="pt-2 border-t border-gray-200/80 space-y-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-bold text-gray-700 flex items-center gap-1">
                        <Route size={13} className="text-red-500" />
                        {Array.isArray(selectedPost.route_points) &&
                        selectedPost.route_points.length > 1
                          ? `Lộ trình di chuyển (${selectedPost.route_points.length} điểm mốc):`
                          : 'Tọa độ ghim đơn điểm:'}
                      </span>
                      <span className="font-bold text-indigo-700">
                        Bán kính hành lang: {selectedPost.radius_meters || 300}m
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {(selectedPost.route_points || []).map((pt, idx) => (
                        <React.Fragment key={pt.order || idx}>
                          <span className="px-2 py-0.5 rounded-md bg-white border border-gray-200 text-[11px] font-bold text-gray-800">
                            #{pt.order || idx + 1}: ({Number(pt.latitude).toFixed(4)},{' '}
                            {Number(pt.longitude).toFixed(4)})
                          </span>
                          {idx < (selectedPost.route_points || []).length - 1 && (
                            <span className="text-gray-400 text-xs font-bold">→</span>
                          )}
                        </React.Fragment>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="p-2.5 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-800 flex items-center justify-between gap-2">
                    <span>Bài đăng này chưa có tọa độ GPS trên bản đồ.</span>
                    <button
                      type="button"
                      onClick={() => openEditLocationModal(selectedPost)}
                      className="px-2.5 py-1 rounded-lg bg-amber-600 text-white font-bold cursor-pointer flex-shrink-0"
                    >
                      Chấm tọa độ ngay
                    </button>
                  </div>
                )}
              </div>

              {/* Danh sách bài đăng đối ứng khớp vị trí / lộ trình (Point-to-Segment) */}
              {selectedPost.latitude != null && (
                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <h4 className="text-xs font-extrabold uppercase tracking-wider text-gray-700">
                      Bài đối ứng khớp vị trí / lộ trình ({routeMatchData?.matches?.length || 0})
                    </h4>
                    <label className="inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-600 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={includeOutOfRadius}
                        onChange={(e) => {
                          const checked = e.target.checked;
                          setIncludeOutOfRadius(checked);
                          loadPostMatches(selectedPost.id, checked);
                        }}
                        className="rounded accent-indigo-600"
                      />
                      Hiện cả bài ngoài bán kính
                    </label>
                  </div>

                  {loadingMatches ? (
                    <div className="py-8 text-center text-xs text-gray-500">
                      Đang tính khoảng cách chiếu vuông góc Point-to-Segment...
                    </div>
                  ) : !routeMatchData?.matches || routeMatchData.matches.length === 0 ? (
                    <div className="p-4 rounded-xl bg-gray-50 border border-gray-200 text-xs text-gray-600 space-y-1">
                      <p className="font-bold text-gray-800">
                        Chưa tìm thấy bài đăng đối ứng nào cùng danh mục nằm trong hành lang{' '}
                        {selectedPost.radius_meters || 300}m.
                      </p>
                      <p className="text-gray-500">
                        Gợi ý: Bạn có thể tích vào ô &ldquo;Hiện cả bài ngoài bán kính&rdquo; để xem khoảng cách thực tế tới các bài đăng khác.
                      </p>
                    </div>
                  ) : (
                    <div className="space-y-2.5">
                      {routeMatchData.matches.map((item) => {
                        const cand = item.candidate_post;
                        const isHighlighted = highlightedCandidate?.id === cand.id;
                        return (
                          <div
                            key={cand.id}
                            className={`p-3 rounded-xl border transition-all ${
                              item.is_matched
                                ? 'bg-emerald-50/50 border-emerald-200'
                                : 'bg-gray-50 border-gray-200'
                            } ${isHighlighted ? 'ring-2 ring-indigo-500' : ''}`}
                          >
                            <div className="flex items-start justify-between gap-2">
                              <div className="min-w-0">
                                <div className="flex items-center gap-1.5 flex-wrap">
                                  <span
                                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-extrabold ${
                                      item.is_matched
                                        ? 'bg-emerald-600 text-white'
                                        : 'bg-gray-200 text-gray-700'
                                    }`}
                                  >
                                    {item.is_matched && <CheckCircle2 size={11} />}
                                    d_min = {item.distance_meters}m
                                  </span>
                                  {cand.category_name && (
                                    <span className="text-[11px] font-bold text-indigo-700 bg-indigo-50 px-2 py-0.5 rounded-md">
                                      {cand.category_name}
                                    </span>
                                  )}
                                </div>
                                <p className="text-xs font-extrabold text-gray-900 mt-1">
                                  {cand.title}
                                </p>
                                <p className="text-[11px] text-gray-600 mt-0.5">
                                  {cand.location_name || 'Chưa rõ địa chỉ'}
                                </p>
                              </div>

                              <button
                                type="button"
                                onClick={() => {
                                  setHighlightedCandidate(cand);
                                  if (
                                    mapInstanceRef.current &&
                                    cand.latitude != null &&
                                    cand.longitude != null
                                  ) {
                                    mapInstanceRef.current.panTo([cand.latitude, cand.longitude]);
                                  }
                                }}
                                className="px-2.5 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-[11px] font-bold flex-shrink-0 cursor-pointer"
                              >
                                So trên bản đồ
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Modal Gắn / Chỉnh sửa Tọa độ & Lộ trình cho bài đăng */}
      {editingPost && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl shadow-2xl border border-gray-200 max-w-3xl w-full max-h-[90vh] overflow-y-auto p-5 space-y-4">
            <div className="flex items-center justify-between border-b border-gray-100 pb-3">
              <div>
                <h3 className="text-base font-extrabold text-gray-900">
                  Cập nhật Vị trí / Lộ trình: {editingPost.title}
                </h3>
                <p className="text-xs text-gray-500">
                  Loại tin: {editingPost.post_type === 'found' ? 'Nhặt được đồ (1 điểm)' : 'Mất đồ (1 điểm hoặc Lộ trình 2–5 điểm)'}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setEditingPost(null)}
                className="p-1.5 rounded-lg hover:bg-gray-100 text-gray-500 cursor-pointer"
              >
                <X size={18} />
              </button>
            </div>

            <div className="space-y-2">
              <label className="text-xs font-bold text-gray-700">
                Địa chỉ hiển thị (Tự động điền khi chấm trên bản đồ hoặc tự gõ):
              </label>
              <input
                type="text"
                value={editAddressText}
                onChange={(e) => setEditAddressText(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-xl border border-gray-200 text-xs outline-none focus:border-indigo-500"
              />
            </div>

            <MapPicker
              postType={editingPost.post_type}
              routePoints={editRoutePoints}
              radiusMeters={editRadiusMeters}
              onChangeRoutePoints={setEditRoutePoints}
              onChangeRadiusMeters={setEditRadiusMeters}
              onAddressResolved={(addr) => setEditAddressText(addr)}
            />

            <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-gray-100">
              <button
                type="button"
                onClick={() => setEditingPost(null)}
                className="px-4 py-2 rounded-xl bg-gray-100 hover:bg-gray-200 text-gray-700 text-xs font-bold cursor-pointer"
              >
                Hủy
              </button>
              <button
                type="button"
                disabled={savingLocation || editRoutePoints.length === 0}
                onClick={handleSaveEditedLocation}
                className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold cursor-pointer disabled:opacity-50"
              >
                {savingLocation ? 'Đang lưu...' : 'Lưu Tọa Độ & Lộ Trình'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default MapExplorer;
