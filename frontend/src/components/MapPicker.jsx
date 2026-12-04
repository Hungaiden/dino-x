import React, { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import {
  MapPin,
  Navigation,
  Route,
  CircleDot,
  Undo2,
  Trash2,
  Loader2,
} from 'lucide-react';
import {
  DEFAULT_MAP_CENTER,
  getCurrentDevicePosition,
  reverseGeocode,
} from '../api/client';
import { setupVietnamMapLayers } from '../utils/leafletVietnamMap';

const createNumberedIcon = (order, postType, isSingleMode) => {
  const isFound = postType === 'found';
  const bgColor = isFound ? '#0f766e' : '#dc2626';
  const ringColor = isFound ? 'rgba(15, 118, 110, 0.25)' : 'rgba(220, 38, 38, 0.25)';
  const label = isSingleMode || isFound ? '●' : String(order);

  return L.divIcon({
    className: 'custom-route-marker',
    html: `
      <div style="
        width: 30px;
        height: 30px;
        border-radius: 9999px;
        background: ${bgColor};
        color: #ffffff;
        font-weight: 800;
        font-size: 13px;
        display: flex;
        align-items: center;
        justify-content: center;
        border: 2.5px solid #ffffff;
        box-shadow: 0 0 0 4px ${ringColor}, 0 4px 10px rgba(0,0,0,0.25);
      ">${label}</div>
    `,
    iconSize: [30, 30],
    iconAnchor: [15, 15],
  });
};

const createDeviceGpsIcon = () =>
  L.divIcon({
    className: 'device-gps-marker',
    html: `
      <div style="
        width: 18px;
        height: 18px;
        border-radius: 9999px;
        background: #2563eb;
        border: 3px solid #ffffff;
        box-shadow: 0 0 0 5px rgba(37, 99, 235, 0.28), 0 2px 6px rgba(0,0,0,0.3);
      "></div>
    `,
    iconSize: [18, 18],
    iconAnchor: [9, 9],
  });

const MapPicker = ({
  postType = 'lost',
  routePoints = [],
  radiusMeters = 300,
  onChangeRoutePoints,
  onChangeRadiusMeters,
  onAddressResolved,
}) => {
  // 'single' (1 điểm + bán kính) | 'route' (quãng đường 2..5 điểm cho tin LOST)
  const [lostPickerMode, setLostPickerMode] = useState('single');
  const [gpsLoading, setGpsLoading] = useState(false);
  const [geocoding, setGeocoding] = useState(false);
  const [deviceCoords, setDeviceCoords] = useState(null);
  const [statusHint, setStatusHint] = useState('');

  const mapContainerRef = useRef(null);
  const mapInstanceRef = useRef(null);
  const overlayLayerRef = useRef(null);
  const deviceMarkerRef = useRef(null);
  const abortControllerRef = useRef(null);

  const effectiveMode = postType === 'found' ? 'single' : lostPickerMode;

  // Giữ reference mới nhất cho click handler trên Leaflet map
  const stateRef = useRef({
    postType,
    effectiveMode,
    routePoints,
    onChangeRoutePoints,
    onAddressResolved,
  });

  useEffect(() => {
    stateRef.current = {
      postType,
      effectiveMode,
      routePoints,
      onChangeRoutePoints,
      onAddressResolved,
    };
  }, [postType, effectiveMode, routePoints, onChangeRoutePoints, onAddressResolved]);

  const triggerReverseGeocode = async (lat, lng) => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;

    setGeocoding(true);
    const result = await reverseGeocode(lat, lng, controller.signal);
    if (abortControllerRef.current === controller) {
      setGeocoding(false);
    }

    if (
      abortControllerRef.current === controller &&
      result &&
      result.addressText &&
      stateRef.current.onAddressResolved
    ) {
      stateRef.current.onAddressResolved(result.addressText);
    }
  };

  // Khởi tạo bản đồ Leaflet và lấy GPS hiện tại đúng 1 lần duy nhất
  useEffect(() => {
    if (!mapContainerRef.current || mapInstanceRef.current) return;

    const map = L.map(mapContainerRef.current, {
      center: [DEFAULT_MAP_CENTER.latitude, DEFAULT_MAP_CENTER.longitude],
      zoom: 16,
    });

    setupVietnamMapLayers(map);

    const overlayGroup = L.layerGroup().addTo(map);
    mapInstanceRef.current = map;
    overlayLayerRef.current = overlayGroup;

    map.on('click', (e) => {
      const lat = Number(e.latlng.lat.toFixed(6));
      const lng = Number(e.latlng.lng.toFixed(6));
      const {
        postType: curType,
        effectiveMode: curMode,
        routePoints: curPts,
        onChangeRoutePoints: onUpdatePts,
      } = stateRef.current;

      if (curType === 'found' || curMode === 'single') {
        const nextPts = [{ order: 1, latitude: lat, longitude: lng }];
        onUpdatePts(nextPts);
        triggerReverseGeocode(lat, lng);
      } else {
        if (curPts.length >= 5) {
          setStatusHint('Lộ trình tối đa 5 điểm mốc. Hãy xóa điểm cuối hoặc chọn lại nếu muốn đổi.');
          return;
        }
        const nextOrder = curPts.length + 1;
        const nextPts = [
          ...curPts,
          { order: nextOrder, latitude: lat, longitude: lng },
        ];
        onUpdatePts(nextPts);
        setStatusHint('');
        if (nextOrder === 1) {
          triggerReverseGeocode(lat, lng);
        }
      }
    });

    // Gọi lấy GPS thiết bị 1 lần duy nhất khi mở bản đồ
    let isMounted = true;
    getCurrentDevicePosition().then((pos) => {
      if (!isMounted || !mapInstanceRef.current) return;
      setDeviceCoords(pos);
      mapInstanceRef.current.setView([pos.latitude, pos.longitude], 16);

      if (!pos.isFallback) {
        if (deviceMarkerRef.current) {
          deviceMarkerRef.current.remove();
        }
        deviceMarkerRef.current = L.marker([pos.latitude, pos.longitude], {
          icon: createDeviceGpsIcon(),
          title: 'Vị trí GPS hiện tại của bạn',
        })
          .addTo(mapInstanceRef.current)
          .bindTooltip('Vị trí GPS của bạn', { direction: 'top' });
      }
    });

    return () => {
      isMounted = false;
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
      map.remove();
      mapInstanceRef.current = null;
      overlayLayerRef.current = null;
      deviceMarkerRef.current = null;
    };
  }, []);

  // Vẽ lại Markers, Circle (nếu 1 điểm) hoặc Polyline (nếu lộ trình 2..5 điểm)
  useEffect(() => {
    const group = overlayLayerRef.current;
    if (!group) return;

    group.clearLayers();

    if (!routePoints || routePoints.length === 0) return;

    const isFound = postType === 'found';
    const isSingle = isFound || effectiveMode === 'single' || routePoints.length === 1;
    const strokeColor = isFound ? '#0f766e' : '#dc2626';

    if (!isFound && isSingle && routePoints.length === 1) {
      L.circle([routePoints[0].latitude, routePoints[0].longitude], {
        radius: Number(radiusMeters) || 300,
        color: strokeColor,
        fillColor: strokeColor,
        fillOpacity: 0.14,
        weight: 2,
      }).addTo(group);
    }

    if (!isFound && routePoints.length > 1) {
      const corridorRadius = Number(radiusMeters) || 300;
      const latlngs = routePoints.map((p) => [p.latitude, p.longitude]);
      // Visualize corridor radius along waypoints
      routePoints.forEach((pt) => {
        L.circle([pt.latitude, pt.longitude], {
          radius: corridorRadius,
          color: strokeColor,
          fillColor: strokeColor,
          fillOpacity: 0.08,
          weight: 1,
          dashArray: '4, 6',
        }).addTo(group);
      });
      L.polyline(latlngs, {
        color: strokeColor,
        weight: 4,
        opacity: 0.9,
        dashArray: '8, 6',
      }).addTo(group);
    }

    routePoints.forEach((pt, idx) => {
      const marker = L.marker([pt.latitude, pt.longitude], {
        icon: createNumberedIcon(pt.order || idx + 1, postType, effectiveMode === 'single'),
      });
      const tooltipText = isFound
        ? 'Vị trí nhặt được đồ'
        : effectiveMode === 'single'
          ? `Vị trí nghi ngờ mất (Bán kính ${radiusMeters}m)`
          : `Điểm mốc #${pt.order || idx + 1} (Hành lang ${radiusMeters}m)`;
      marker.bindTooltip(tooltipText, { direction: 'top' });
      marker.addTo(group);
    });
  }, [routePoints, radiusMeters, postType, effectiveMode]);

  const handleSwitchMode = (nextMode) => {
    setLostPickerMode(nextMode);
    setStatusHint('');
    if (nextMode === 'single' && routePoints.length > 1) {
      onChangeRoutePoints(routePoints.slice(0, 1));
    }
  };

  const handleUseMyCurrentLocation = async () => {
    setGpsLoading(true);
    setStatusHint('');
    const pos = await getCurrentDevicePosition();
    setGpsLoading(false);
    setDeviceCoords(pos);

    if (mapInstanceRef.current) {
      mapInstanceRef.current.setView([pos.latitude, pos.longitude], 17);
      if (deviceMarkerRef.current) {
        deviceMarkerRef.current.remove();
      }
      deviceMarkerRef.current = L.marker([pos.latitude, pos.longitude], {
        icon: createDeviceGpsIcon(),
      })
        .addTo(mapInstanceRef.current)
        .bindTooltip(
          pos.isFallback ? 'Tọa độ trung tâm mặc định' : 'Vị trí GPS của bạn',
          { direction: 'top' }
        );
    }

    if (effectiveMode === 'route' && routePoints.length > 0) {
      if (routePoints.length < 5) {
        const nextPts = [
          ...routePoints,
          { order: routePoints.length + 1, latitude: pos.latitude, longitude: pos.longitude },
        ];
        onChangeRoutePoints(nextPts);
      } else {
        setStatusHint('Đã đủ tối đa 5 điểm mốc; bản đồ đã di chuyển tới vị trí hiện tại của bạn.');
      }
    } else {
      const pinned = [{ order: 1, latitude: pos.latitude, longitude: pos.longitude }];
      onChangeRoutePoints(pinned);
    }
    triggerReverseGeocode(pos.latitude, pos.longitude);

    if (pos.isFallback) {
      setStatusHint('Không lấy được quyền GPS từ trình duyệt, đã đưa về tọa độ trung tâm mặc định.');
    }
  };

  const handleUndoLastPoint = () => {
    if (routePoints.length === 0) return;
    const next = routePoints.slice(0, -1);
    onChangeRoutePoints(next);
    setStatusHint('');
  };

  const handleClearAllPoints = () => {
    onChangeRoutePoints([]);
    setStatusHint('');
  };

  return (
    <div className="space-y-3 rounded-2xl border border-slate-200 bg-slate-50/80 p-4">
      {/* Header & Nút chọn chế độ */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
        <div>
          <p className="text-sm font-bold text-[#0d1c2e] flex items-center gap-1.5">
            <MapPin
              size={16}
              className={postType === 'found' ? 'text-[#0f766e]' : 'text-[#dc2626]'}
            />
            {postType === 'found'
              ? 'Chọn vị trí nhặt được đồ trên Bản đồ (1 điểm duy nhất)'
              : 'Chọn vị trí hoặc lộ trình làm rơi đồ trên Bản đồ'}
          </p>
          <p className="text-xs text-[#64748b] mt-0.5">
            {postType === 'found'
              ? 'Click lên bản đồ để đặt ghim tại nơi bạn nhặt được đồ.'
              : effectiveMode === 'single'
                ? 'Click lên bản đồ để ghim 1 điểm và điều chỉnh vòng tròn bán kính nghi ngờ rơi.'
                : 'Click liên tiếp lên bản đồ từ 2 đến tối đa 5 điểm mốc theo thứ tự quãng đường bạn đã đi qua.'}
          </p>
        </div>

        <button
          type="button"
          onClick={handleUseMyCurrentLocation}
          disabled={gpsLoading}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-[#0f766e] hover:bg-[#005c55] text-white text-xs font-bold shadow-xs transition-all flex-shrink-0 cursor-pointer disabled:opacity-60"
        >
          {gpsLoading ? <Loader2 size={14} className="animate-spin" /> : <Navigation size={14} />}
          Vị trí của tôi
        </button>
      </div>

      {/* Chuyển đổi 2 chế độ riêng cho Tin Mất Đồ (LOST) */}
      {postType === 'lost' && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 p-1 bg-white rounded-xl border border-slate-200">
          <button
            type="button"
            onClick={() => handleSwitchMode('single')}
            className={`flex items-center justify-center gap-1.5 py-2 px-3 rounded-lg text-xs font-bold transition-all cursor-pointer ${
              effectiveMode === 'single'
                ? 'bg-red-50 text-[#dc2626] border border-red-200 shadow-2xs'
                : 'text-[#475569] hover:bg-slate-100'
            }`}
          >
            <CircleDot size={15} />
            Chế độ 1: Nhớ vị trí / khu vực (1 điểm + Bán kính)
          </button>

          <button
            type="button"
            onClick={() => handleSwitchMode('route')}
            className={`flex items-center justify-center gap-1.5 py-2 px-3 rounded-lg text-xs font-bold transition-all cursor-pointer ${
              effectiveMode === 'route'
                ? 'bg-red-50 text-[#dc2626] border border-red-200 shadow-2xs'
                : 'text-[#475569] hover:bg-slate-100'
            }`}
          >
            <Route size={15} />
            Chế độ 2: Đi qua quãng đường (2 – 5 điểm mốc)
          </button>
        </div>
      )}

      {/* Khung Bản đồ tương tác Leaflet */}
      <div className="relative rounded-xl overflow-hidden border border-slate-200 shadow-xs">
        <div ref={mapContainerRef} className="w-full h-72 sm:h-80 bg-slate-100" />

        {geocoding && (
          <div className="absolute top-2.5 right-2.5 z-[400] bg-white/95 backdrop-blur-xs px-3 py-1.5 rounded-lg shadow-sm border border-slate-200 flex items-center gap-1.5 text-xs font-semibold text-[#0f766e]">
            <Loader2 size={13} className="animate-spin" />
            Đang phân giải địa chỉ từ tọa độ...
          </div>
        )}
      </div>

      {statusHint && (
        <p className="text-xs font-semibold text-amber-700 bg-amber-50 border border-amber-200 px-3 py-1.5 rounded-lg">
          {statusHint}
        </p>
      )}

      {/* Thanh điều khiển Bán kính (cho LOST) & Nút Xóa điểm / Chọn lại */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
        {postType === 'lost' ? (
          <div className="flex-1 space-y-1">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-gray-700">
                {effectiveMode === 'single'
                  ? 'Bán kính khoanh vùng nghi ngờ rơi:'
                  : 'Bề rộng hành lang nghi ngờ rơi dọc theo lộ trình:'}
              </span>
              <span className="font-extrabold text-red-600 bg-red-50 px-2 py-0.5 rounded-md border border-red-200">
                {radiusMeters} mét
              </span>
            </div>
            <input
              type="range"
              min="100"
              max="2000"
              step="50"
              value={radiusMeters}
              onChange={(e) => onChangeRadiusMeters(Number(e.target.value))}
              className="w-full accent-red-600 cursor-pointer"
            />
            <div className="flex justify-between text-[10px] text-gray-400 font-medium">
              <span>100m (Chính xác cao)</span>
              <span>300m (Mặc định)</span>
              <span>1000m</span>
              <span>2000m (Khu vực rộng)</span>
            </div>
          </div>
        ) : (
          <div className="text-xs text-gray-500">
            {deviceCoords && !deviceCoords.isFallback && (
              <span>Đã định vị GPS thiết bị: ({deviceCoords.latitude}, {deviceCoords.longitude})</span>
            )}
          </div>
        )}

        {routePoints.length > 0 && (
          <div className="flex items-center gap-2 flex-shrink-0">
            {effectiveMode === 'route' && routePoints.length > 1 && (
              <button
                type="button"
                onClick={handleUndoLastPoint}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-white hover:bg-gray-100 text-gray-700 border border-gray-200 text-xs font-semibold transition-all cursor-pointer"
              >
                <Undo2 size={13} />
                Xóa điểm vừa chấm
              </button>
            )}
            <button
              type="button"
              onClick={handleClearAllPoints}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-white hover:bg-red-50 text-red-600 border border-red-200 text-xs font-semibold transition-all cursor-pointer"
            >
              <Trash2 size={13} />
              Chọn lại từ đầu
            </button>
          </div>
        )}
      </div>

      {/* Danh sách tóm tắt các điểm mốc đã chấm */}
      {routePoints.length > 0 && (
        <div className="pt-2 border-t border-gray-200/80 flex flex-wrap items-center gap-2">
          <span className="text-xs font-bold text-gray-600">
            {postType === 'found'
              ? 'Tọa độ nhặt:'
              : routePoints.length === 1
                ? 'Tọa độ ghim:'
                : `Lộ trình (${routePoints.length}/5 điểm):`}
          </span>
          {routePoints.map((pt, idx) => (
            <React.Fragment key={pt.order || idx}>
              <span
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-bold border ${
                  postType === 'found'
                    ? 'bg-[#f0fdfa] text-[#0f766e] border-[#99f6e4]'
                    : 'bg-red-50 text-[#dc2626] border-red-200'
                }`}
              >
                #{pt.order || idx + 1}: ({pt.latitude.toFixed(4)}, {pt.longitude.toFixed(4)})
              </span>
              {idx < routePoints.length - 1 && (
                <span className="text-gray-400 font-bold text-xs">→</span>
              )}
            </React.Fragment>
          ))}
        </div>
      )}
    </div>
  );
};

export default MapPicker;
