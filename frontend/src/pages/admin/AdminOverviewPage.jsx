import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  ExternalLink,
  FileText,
  Handshake,
  Loader2,
  RefreshCw,
  SlidersHorizontal,
  X,
} from 'lucide-react';
import {
  downloadAdminPostsCsv,
  extractApiErrorMessage,
  getAdminOverview,
  reviewAdminReport,
} from '../../api/client';
import {
  REPORT_REASON_LABELS,
  formatRelativeTime,
  formatShortCode,
  formatShortDate,
} from '../../utils/formatters';

const AdminOverviewPage = () => {
  const [days, setDays] = useState(30);
  const [reloadTick, setReloadTick] = useState(0);
  const requestKey = `${days}:${reloadTick}`;
  const [loadedKey, setLoadedKey] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [actionError, setActionError] = useState('');
  const [exporting, setExporting] = useState(false);
  const [reviewBusyId, setReviewBusyId] = useState(null);

  useEffect(() => {
    let cancelled = false;
    getAdminOverview(days)
      .then((res) => {
        if (cancelled) return;
        setData(res);
        setError('');
        setLoadedKey(requestKey);
      })
      .catch((err) => {
        if (cancelled) return;
        setData(null);
        setError(extractApiErrorMessage(err, 'Không thể tải số liệu tổng quan hệ thống.'));
        setLoadedKey(requestKey);
      });
    return () => {
      cancelled = true;
    };
  }, [days, requestKey]);

  const loading = loadedKey !== requestKey;

  const triggerReload = () => {
    setReloadTick((t) => t + 1);
  };

  const handleExportCsv = async () => {
    setExporting(true);
    setActionError('');
    try {
      await downloadAdminPostsCsv();
    } catch (err) {
      setActionError(extractApiErrorMessage(err, 'Không thể xuất báo cáo CSV. Vui lòng thử lại.'));
    } finally {
      setExporting(false);
    }
  };

  const handleQuickReview = async (reportId, action) => {
    setReviewBusyId(reportId);
    setActionError('');
    try {
      await reviewAdminReport(reportId, action);
      triggerReload();
    } catch (err) {
      setActionError(extractApiErrorMessage(err, 'Không thể duyệt báo cáo vi phạm lúc này.'));
    } finally {
      setReviewBusyId(null);
    }
  };

  if (loading) {
    return (
      <div className="py-24 flex flex-col items-center gap-3 text-[#64748b]">
        <Loader2 size={28} className="animate-spin text-[#0f766e]" />
        <span className="text-sm font-medium">Đang tải số liệu tổng quan...</span>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="py-16 max-w-lg mx-auto">
        <div className="bg-white rounded-3xl border border-red-200 p-8 text-center space-y-4">
          <AlertTriangle size={32} className="text-[#dc2626] mx-auto" />
          <h2 className="text-lg font-extrabold text-[#0d1c2e]">Không thể tải trang tổng quan</h2>
          <p className="text-sm text-[#64748b]">
            {error || 'Dữ liệu thống kê hiện chưa sẵn sàng.'}
          </p>
          <button
            type="button"
            onClick={triggerReload}
            className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-xl bg-[#0f766e] hover:bg-[#005c55] text-white text-xs font-bold cursor-pointer"
          >
            <RefreshCw size={14} /> Thử lại
          </button>
        </div>
      </div>
    );
  }

  const maxDaily = Math.max(
    1,
    ...(data.daily_activity || []).map((pt) => pt.lost + pt.found)
  );

  return (
    <div className="space-y-6">
      {/* Header matching Figma 1:2315 */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold text-[#0d1c2e]">Tổng quan hệ thống</h1>
          <p className="text-sm text-[#64748b] mt-0.5">
            Dữ liệu thời gian thực và các hạng mục cần điều hành hôm nay
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <select
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="px-3.5 py-2.5 rounded-xl border border-slate-200 bg-white text-xs font-bold text-[#3e4947]"
          >
            <option value={7}>7 ngày qua</option>
            <option value={14}>14 ngày qua</option>
            <option value={30}>30 ngày qua</option>
          </select>

          <button
            type="button"
            disabled={exporting}
            onClick={handleExportCsv}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#0f766e] hover:bg-[#005c55] text-white text-xs font-bold shadow-xs cursor-pointer"
          >
            <Download size={14} /> {exporting ? 'Đang xuất...' : 'Xuất báo cáo CSV'}
          </button>
        </div>
      </div>

      {actionError && (
        <div className="px-4 py-3 rounded-2xl bg-red-50 border border-red-200 text-xs font-semibold text-[#dc2626] flex items-center justify-between gap-3">
          <span>{actionError}</span>
          <button type="button" onClick={() => setActionError('')} className="cursor-pointer">
            <X size={15} />
          </button>
        </div>
      )}

      {/* 4 KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-2">
          <div className="flex items-center justify-between text-xs font-bold text-[#64748b]">
            <span>Bài đăng đang hoạt động</span>
            <FileText size={17} className="text-[#0f766e]" />
          </div>
          <div className="text-3xl font-extrabold text-[#0d1c2e]">{data.active_posts}</div>
          <div className="flex items-center gap-3 text-xs font-semibold">
            <span className="text-[#dc2626]">{data.active_lost} Báo mất</span>
            <span className="text-slate-300">•</span>
            <span className="text-[#0f766e]">{data.active_found} Nhặt được</span>
          </div>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-2">
          <div className="flex items-center justify-between text-xs font-bold text-[#64748b]">
            <span>Đã trao trả thành công</span>
            <CheckCircle2 size={17} className="text-emerald-600" />
          </div>
          <div className="text-3xl font-extrabold text-[#0d1c2e]">{data.resolved_posts}</div>
          <div className="text-xs font-semibold text-emerald-700">
            {data.confirmed_matches} cặp đã xác nhận 2 chiều
          </div>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-2">
          <div className="flex items-center justify-between text-xs font-bold text-[#64748b]">
            <span>Yêu cầu khớp chờ xác minh</span>
            <Handshake size={17} className="text-blue-600" />
          </div>
          <div className="text-3xl font-extrabold text-[#0d1c2e]">{data.pending_matches}</div>
          <div className="text-xs font-semibold text-[#64748b]">
            Cần xác minh danh tính 2 chiều
          </div>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-2">
          <div className="flex items-center justify-between text-xs font-bold text-[#64748b]">
            <span>Báo cáo vi phạm mới</span>
            <AlertTriangle size={17} className="text-[#dc2626]" />
          </div>
          <div className="text-3xl font-extrabold text-[#dc2626]">{data.pending_reports}</div>
          <Link
            to="/admin/posts"
            className="inline-block text-xs font-bold text-[#0f766e] hover:underline"
          >
            Xử lý ngay →
          </Link>
        </div>
      </div>

      {/* Chart + Top Categories */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-8 bg-white rounded-3xl border border-slate-200 p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-extrabold text-[#0d1c2e]">
                Hoạt động {days} ngày gần nhất
              </h2>
              <p className="text-xs text-[#64748b]">Tần suất đăng tin Báo mất / Nhặt được theo ngày</p>
            </div>
            <div className="flex items-center gap-3 text-xs font-semibold text-[#475569]">
              <span className="inline-flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-xs bg-[#dc2626]" /> Báo mất
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-xs bg-[#0f766e]" /> Nhặt được
              </span>
            </div>
          </div>

          <div className="h-52 flex items-end gap-1.5 pt-4 border-b border-slate-100">
            {(data.daily_activity || []).map((pt) => {
              const totalDay = (pt.lost || 0) + (pt.found || 0);
              const totalH =
                totalDay > 0 ? Math.min(100, Math.max(8, Math.round((totalDay / maxDaily) * 100))) : 0;
              let foundH = totalDay > 0 ? Math.round((pt.found / totalDay) * totalH) : 0;
              let lostH = totalDay > 0 ? totalH - foundH : 0;
              if (pt.found > 0 && foundH < 4) {
                foundH = Math.min(4, totalH);
                lostH = Math.max(0, totalH - foundH);
              }
              if (pt.lost > 0 && lostH < 4) {
                lostH = Math.min(4, totalH);
                foundH = Math.max(0, totalH - lostH);
              }
              return (
                <div
                  key={pt.date}
                  title={`${pt.date}: ${pt.lost} mất, ${pt.found} nhặt, ${pt.resolved} đã trả`}
                  className="flex-1 flex flex-col justify-end items-center h-full group"
                >
                  <div className="w-full max-w-[18px] flex flex-col justify-end h-full gap-0.5">
                    {pt.found > 0 && (
                      <div
                        className="w-full rounded-t bg-[#0f766e]/85 group-hover:bg-[#0f766e]"
                        style={{ height: `${foundH}%` }}
                      />
                    )}
                    {pt.lost > 0 && (
                      <div
                        className="w-full rounded-b bg-[#dc2626]/80 group-hover:bg-[#dc2626]"
                        style={{ height: `${lostH}%` }}
                      />
                    )}
                    {pt.lost === 0 && pt.found === 0 && (
                      <div className="w-full h-1 bg-slate-100 rounded" />
                    )}
                  </div>
                </div>
              );
            })}
          </div>
          <div className="flex justify-between text-[11px] font-semibold text-[#64748b]">
            <span>{formatShortDate(data.daily_activity?.[0]?.date)}</span>
            <span>
              {formatShortDate(
                data.daily_activity?.[Math.floor((data.daily_activity?.length || 1) / 2)]?.date
              )}
            </span>
            <span>Hôm nay</span>
          </div>
        </div>

        {/* Top Categories Distribution */}
        <div className="lg:col-span-4 bg-white rounded-3xl border border-slate-200 p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-base font-extrabold text-[#0d1c2e]">Top danh mục thất lạc</h2>
              <p className="text-xs text-[#64748b]">Phân bố theo số lượng bài đăng</p>
            </div>
            <Link
              to="/admin/users"
              className="text-xs font-bold text-[#0f766e] hover:underline inline-flex items-center gap-1"
            >
              <SlidersHorizontal size={12} /> Cấu hình
            </Link>
          </div>

          <div className="space-y-3">
            {(data.category_distribution || []).slice(0, 6).map((item) => (
              <div key={item.name} className="space-y-1">
                <div className="flex justify-between text-xs font-bold">
                  <span className="text-[#0d1c2e] truncate">{item.name}</span>
                  <span className="text-[#64748b] shrink-0">
                    {item.count} ({item.percentage}%)
                  </span>
                </div>
                <div className="h-2 bg-slate-100 rounded-full overflow-hidden">
                  <div
                    className="h-full rounded-full bg-[#0f766e]"
                    style={{ width: `${Math.min(100, Math.max(4, item.percentage))}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Quick Pending Violation Reports Table */}
      <div className="bg-white rounded-3xl border border-slate-200 p-6 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <h2 className="text-base font-extrabold text-[#0d1c2e]">
              Báo cáo vi phạm cần duyệt nhanh
            </h2>
            <span className="px-2.5 py-0.5 rounded-full bg-red-50 text-[#dc2626] text-xs font-bold">
              {data.pending_reports} chờ xử lý
            </span>
          </div>
          <Link to="/admin/posts" className="text-xs font-bold text-[#0f766e] hover:underline">
            Xem tất cả báo cáo →
          </Link>
        </div>

        {!data.recent_pending_reports || data.recent_pending_reports.length === 0 ? (
          <div className="py-8 text-center text-sm text-[#64748b]">
            Hiện không có báo cáo vi phạm nào đang chờ xử lý.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[#64748b] uppercase text-[11px]">
                  <th className="py-2.5 pr-4">Bài đăng</th>
                  <th className="py-2.5 pr-4">Người báo cáo</th>
                  <th className="py-2.5 pr-4">Lý do vi phạm</th>
                  <th className="py-2.5 pr-4">Thời gian</th>
                  <th className="py-2.5 text-right">Thao tác</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.recent_pending_reports.map((rep) => (
                  <tr key={rep.id} className="hover:bg-slate-50/70">
                    <td className="py-3 pr-4">
                      <div className="font-bold text-[#0d1c2e] line-clamp-1">
                        {rep.post?.title || 'Bài đăng đã xóa'}
                      </div>
                      <div className="text-[11px] text-[#64748b]">
                        {formatShortCode(rep.post?.id)} •{' '}
                        {rep.post?.post_type === 'lost' ? 'Báo mất' : 'Nhặt được'}
                      </div>
                    </td>
                    <td className="py-3 pr-4">
                      <div className="font-semibold text-[#0d1c2e]">{rep.reporter_name}</div>
                      <div className="text-[11px] text-[#64748b]">{rep.reporter_email || ''}</div>
                    </td>
                    <td className="py-3 pr-4">
                      <span className="px-2 py-0.5 rounded-md bg-red-50 text-[#dc2626] font-bold">
                        {REPORT_REASON_LABELS[rep.reason] || rep.reason}
                      </span>
                    </td>
                    <td className="py-3 pr-4 text-[#64748b]">
                      {formatRelativeTime(rep.created_at)}
                    </td>
                    <td className="py-3 text-right space-x-1.5 whitespace-nowrap">
                      {rep.post?.id && (
                        <Link
                          to={`/posts/${rep.post.id}`}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 font-bold text-[#3e4947]"
                        >
                          Xem <ExternalLink size={11} />
                        </Link>
                      )}
                      <button
                        type="button"
                        disabled={reviewBusyId === rep.id}
                        onClick={() => handleQuickReview(rep.id, 'hide_post')}
                        className="px-2.5 py-1 rounded-lg bg-[#dc2626] disabled:opacity-50 text-white font-bold cursor-pointer"
                      >
                        {reviewBusyId === rep.id ? 'Đang xử lý...' : 'Ẩn bài'}
                      </button>
                      <button
                        type="button"
                        disabled={reviewBusyId === rep.id}
                        onClick={() => handleQuickReview(rep.id, 'dismiss')}
                        className="px-2.5 py-1 rounded-lg bg-slate-100 disabled:opacity-50 text-[#475569] font-bold cursor-pointer"
                      >
                        Bỏ qua
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};

export default AdminOverviewPage;
