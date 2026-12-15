import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  fetchEvidenceMediaBlob,
  fetchEvidenceReviews,
  fetchProjectActivities,
  fetchProjectAssignments,
  fetchProjectEvidence,
  reassignEvidenceActivity,
  requestEvidenceAnalysis,
  reviewEvidence,
} from '../../services/apiClient';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { PinIcon } from '../ui/Icons';
import { SelectInput, TextArea } from '../ui/Input';
import { Modal } from '../ui/Modal';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import './EvidenceGallerySection.css';

function formatTimestamp(isoString) {
  if (!isoString) return 'N/A';
  const dt = new Date(isoString);
  if (Number.isNaN(dt.getTime())) return isoString;
  return dt.toLocaleString();
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function normalizeVerificationStatus(rawStatus) {
  if (rawStatus === 'verified') return 'verified';
  if (rawStatus === 'rejected' || rawStatus === 'outside_geofence') return 'rejected';
  return 'unverified';
}

function verificationTone(rawStatus) {
  const normalized = normalizeVerificationStatus(rawStatus);
  if (normalized === 'verified') return 'on_track';
  if (normalized === 'rejected') return 'delayed';
  return 'at_risk';
}

function verificationLabel(rawStatus) {
  const normalized = normalizeVerificationStatus(rawStatus);
  if (normalized === 'verified') return 'Verified';
  if (normalized === 'rejected') return 'Rejected';
  return 'Unverified';
}

function reviewStatusTone(rawStatus) {
  if (rawStatus === 'approved') return 'on_track';
  if (rawStatus === 'flagged') return 'delayed';
  if (rawStatus === 'reupload_requested') return 'at_risk';
  return 'neutral';
}

function reviewStatusLabel(rawStatus) {
  if (rawStatus === 'approved') return 'Approved';
  if (rawStatus === 'flagged') return 'Flagged';
  if (rawStatus === 'reupload_requested') return 'Re-upload Requested';
  return 'Pending Review';
}

function AuthenticatedMedia({
  projectId,
  evidenceId,
  mediaType,
  alt,
  filename,
  mode = 'thumb',
}) {
  const [blobUrl, setBlobUrl] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    let createdUrl = '';
    setLoading(true);
    setError('');
    setBlobUrl('');

    fetchEvidenceMediaBlob(projectId, evidenceId, controller.signal)
      .then((blob) => {
        createdUrl = URL.createObjectURL(blob);
        setBlobUrl(createdUrl);
        setLoading(false);
      })
      .catch((err) => {
        if (err?.name === 'AbortError') return;
        setError(err?.message || 'Preview unavailable');
        setLoading(false);
      });

    return () => {
      controller.abort();
      if (createdUrl) {
        URL.revokeObjectURL(createdUrl);
      }
    };
  }, [projectId, evidenceId]);

  if (loading) {
    return (
      <div className={`ev-media-state ev-media-state--${mode}`}>
        <span>Loading media...</span>
      </div>
    );
  }

  if (error || !blobUrl) {
    return (
      <div className={`ev-media-state ev-media-state--${mode} ev-media-state--error`}>
        <span>{error || 'Media unavailable'}</span>
      </div>
    );
  }

  if (mediaType === 'video') {
    if (mode === 'detail') {
      return (
        <div className="ev-detail-media-wrap">
          <video
            src={blobUrl}
            controls
            playsInline
            className="ev-detail-media__video"
          />
          <a
            href={blobUrl}
            download={filename || 'evidence-video'}
            className="ev-detail-media__download mono"
          >
            Download original video
          </a>
        </div>
      );
    }
    return (
      <div className="ev-gallery-thumb-box">
        <video
          src={blobUrl}
          muted
          playsInline
          preload="metadata"
          className="ev-gallery-thumb__media"
        />
        <span className="ev-gallery-thumb__tag mono">VIDEO</span>
      </div>
    );
  }

  if (mode === 'detail') {
    return (
      <div className="ev-detail-media-wrap">
        <img src={blobUrl} alt={alt} className="ev-detail-media__img" />
        <a
          href={blobUrl}
          download={filename || 'evidence-photo'}
          className="ev-detail-media__download mono"
        >
          Download original photo
        </a>
      </div>
    );
  }

  return (
    <div className="ev-gallery-thumb-box">
      <img src={blobUrl} alt={alt} className="ev-gallery-thumb__media" />
    </div>
  );
}

export function EvidenceGallerySection({
  projects = [],
  user,
  refreshTrigger = 0,
  onRequestReplacementUpload = null,
}) {
  const isEngineer = user?.role === 'site_engineer';

  const [filterProjectId, setFilterProjectId] = useState('all');
  const [filterActivityId, setFilterActivityId] = useState('all');
  const [filterEngineerId, setFilterEngineerId] = useState('all');
  const [filterStatus, setFilterStatus] = useState('all');
  const [filterReviewStatus, setFilterReviewStatus] = useState('all');

  const [items, setItems] = useState([]);
  const [activitiesById, setActivitiesById] = useState({});
  const [engineersById, setEngineersById] = useState({});
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [selectedEvidence, setSelectedEvidence] = useState(null);
  const [analysisStatus, setAnalysisStatus] = useState(null);
  const [requestingAnalysis, setRequestingAnalysis] = useState(false);

  // Review workflow state
  const [reviewData, setReviewData] = useState(null);
  const [loadingReview, setLoadingReview] = useState(false);
  const [reviewError, setReviewError] = useState('');
  const [reviewNotes, setReviewNotes] = useState('');
  const [submittingReview, setSubmittingReview] = useState(false);
  const [reassignActivityId, setReassignActivityId] = useState('');
  const [reassignNotes, setReassignNotes] = useState('');
  const [submittingReassign, setSubmittingReassign] = useState(false);
  const [reviewNotice, setReviewNotice] = useState('');

  const projectsById = useMemo(() => {
    const map = {};
    projects.forEach((proj) => {
      map[proj.id] = proj;
    });
    return map;
  }, [projects]);

  const loadGalleryData = useCallback(async () => {
    if (!projects.length) {
      setItems([]);
      setActivitiesById({});
      setEngineersById({});
      return;
    }

    const targetProjects =
      filterProjectId === 'all'
        ? projects
        : projects.filter((proj) => String(proj.id) === String(filterProjectId));

    setLoading(true);
    setLoadError('');

    try {
      const results = await Promise.all(
        targetProjects.map(async (proj) => {
          const [evList, actList, assignList] = await Promise.all([
            fetchProjectEvidence(proj.id),
            fetchProjectActivities(proj.id),
            isEngineer ? Promise.resolve([]) : fetchProjectAssignments(proj.id),
          ]);
          return {
            project: proj,
            evList: Array.isArray(evList) ? evList : [],
            actList: Array.isArray(actList) ? actList : [],
            assignList: Array.isArray(assignList) ? assignList : [],
          };
        })
      );

      const nextActivities = {};
      const nextEngineers = {};
      const combinedEvidence = [];

      if (user?.id) {
        nextEngineers[user.id] = {
          id: user.id,
          username: user.username,
          email: user.email,
        };
      }

      results.forEach(({ project, evList, actList, assignList }) => {
        actList.forEach((act) => {
          nextActivities[act.id] = {
            ...act,
            projectName: project.name,
          };
        });
        assignList.forEach((assign) => {
          if (assign.engineer) {
            nextEngineers[assign.engineer.id] = assign.engineer;
          }
        });
        evList.forEach((ev) => {
          combinedEvidence.push(ev);
        });
      });

      // Order newest evidence submissions first
      combinedEvidence.sort((a, b) => {
        const timeA = new Date(a.uploaded_at || a.captured_at || 0).getTime();
        const timeB = new Date(b.uploaded_at || b.captured_at || 0).getTime();
        if (timeB !== timeA) return timeB - timeA;
        return (b.id || 0) - (a.id || 0);
      });

      setActivitiesById(nextActivities);
      setEngineersById(nextEngineers);
      setItems(combinedEvidence);
    } catch (error) {
      setLoadError(error.message || 'Could not load project evidence.');
    } finally {
      setLoading(false);
    }
  }, [projects, filterProjectId, isEngineer, user?.id, user?.username, user?.email]);

  useEffect(() => {
    loadGalleryData();
  }, [loadGalleryData, refreshTrigger]);

  // Reset activity & engineer filter if no longer valid for selected project
  useEffect(() => {
    if (filterActivityId !== 'all' && !activitiesById[Number(filterActivityId)]) {
      setFilterActivityId('all');
    }
  }, [activitiesById, filterActivityId]);

  const activityOptions = useMemo(() => {
    return Object.values(activitiesById).sort((a, b) =>
      (a.name || '').localeCompare(b.name || '')
    );
  }, [activitiesById]);

  const engineerOptions = useMemo(() => {
    const idSet = new Set();
    Object.keys(engineersById).forEach((id) => {
      // Include only site engineers (or uploaders present in evidence)
      const eng = engineersById[id];
      if (!eng.role || eng.role === 'site_engineer') {
        idSet.add(Number(id));
      }
    });
    items.forEach((ev) => {
      if (ev.uploaded_by_id) idSet.add(Number(ev.uploaded_by_id));
    });

    return Array.from(idSet)
      .map((id) => ({
        id,
        label: engineersById[id]?.username || `Engineer #${id}`,
      }))
      .sort((a, b) => a.label.localeCompare(b.label));
  }, [engineersById, items]);

  const filteredItems = useMemo(() => {
    return items.filter((item) => {
      if (filterProjectId !== 'all' && String(item.project_id) !== String(filterProjectId)) {
        return false;
      }
      if (
        filterActivityId !== 'all' &&
        String(item.activity_id) !== String(filterActivityId)
      ) {
        return false;
      }
      if (
        filterEngineerId !== 'all' &&
        String(item.uploaded_by_id) !== String(filterEngineerId)
      ) {
        return false;
      }
      if (
        filterStatus !== 'all' &&
        normalizeVerificationStatus(item.location_verification_status) !== filterStatus
      ) {
        return false;
      }
      if (
        filterReviewStatus !== 'all' &&
        (item.review_status || 'pending') !== filterReviewStatus
      ) {
        return false;
      }
      return true;
    });
  }, [items, filterProjectId, filterActivityId, filterEngineerId, filterStatus, filterReviewStatus]);

  const statusCounts = useMemo(() => {
    const counts = { all: items.length, verified: 0, rejected: 0, unverified: 0 };
    items.forEach((item) => {
      counts[normalizeVerificationStatus(item.location_verification_status)] += 1;
    });
    return counts;
  }, [items]);

  function getEngineerName(uploadedById) {
    return engineersById[uploadedById]?.username || `Engineer #${uploadedById}`;
  }

  function getProjectName(projectId) {
    return projectsById[projectId]?.name || `Project #${projectId}`;
  }

  function getActivityName(activityId) {
    return activitiesById[activityId]?.name || `Activity #${activityId}`;
  }

  async function loadReviewDetails(projectId, evidenceId) {
    setLoadingReview(true);
    setReviewError('');
    try {
      const data = await fetchEvidenceReviews(projectId, evidenceId);
      setReviewData(data);
      if (data?.evidence) {
        setSelectedEvidence(data.evidence);
        setReviewNotes(data.evidence.review_notes || '');
        setReassignActivityId(String(data.evidence.activity_id || ''));
        setItems((prev) =>
          prev.map((ev) => (ev.id === data.evidence.id ? data.evidence : ev))
        );
      }
    } catch (err) {
      setReviewError(err.message || 'Unable to load review history.');
    } finally {
      setLoadingReview(false);
    }
  }

  function openEvidenceDetail(item) {
    setAnalysisStatus(null);
    setReviewNotice('');
    setReviewError('');
    setReassignNotes('');
    setReviewData(null);
    setSelectedEvidence(item);
    setReviewNotes(item.review_notes || '');
    setReassignActivityId(String(item.activity_id || ''));
    loadReviewDetails(item.project_id, item.id);
  }

  async function handleReviewDecision(nextStatus) {
    if (!selectedEvidence || submittingReview) return;
    setSubmittingReview(true);
    setReviewError('');
    setReviewNotice('');
    try {
      const res = await reviewEvidence(selectedEvidence.project_id, selectedEvidence.id, {
        reviewStatus: nextStatus,
        reviewNotes: reviewNotes.trim(),
      });
      if (res?.evidence) {
        setSelectedEvidence(res.evidence);
        setItems((prev) =>
          prev.map((ev) => (ev.id === res.evidence.id ? res.evidence : ev))
        );
      }
      setReviewNotice(`Evidence marked as ${reviewStatusLabel(nextStatus)}.`);
      await loadReviewDetails(selectedEvidence.project_id, selectedEvidence.id);
    } catch (err) {
      setReviewError(err.message || 'Unable to update evidence review.');
    } finally {
      setSubmittingReview(false);
    }
  }

  async function handleReassignActivity() {
    if (!selectedEvidence || !reassignActivityId || submittingReassign) return;
    if (String(reassignActivityId) === String(selectedEvidence.activity_id)) {
      setReviewError('Select a different activity before reassigning.');
      return;
    }
    setSubmittingReassign(true);
    setReviewError('');
    setReviewNotice('');
    try {
      const res = await reassignEvidenceActivity(
        selectedEvidence.project_id,
        selectedEvidence.id,
        {
          activityId: Number(reassignActivityId),
          notes: reassignNotes.trim(),
        }
      );
      if (res?.evidence) {
        setSelectedEvidence(res.evidence);
        setItems((prev) =>
          prev.map((ev) => (ev.id === res.evidence.id ? res.evidence : ev))
        );
      }
      setReassignNotes('');
      setReviewNotice(`Evidence reassigned to ${getActivityName(Number(reassignActivityId))}.`);
      await loadReviewDetails(selectedEvidence.project_id, selectedEvidence.id);
    } catch (err) {
      setReviewError(err.message || 'Unable to reassign evidence activity.');
    } finally {
      setSubmittingReassign(false);
    }
  }

  const selectedProjectActivities = useMemo(() => {
    if (!selectedEvidence) return [];
    return Object.values(activitiesById)
      .filter((act) => Number(act.project_id) === Number(selectedEvidence.project_id))
      .sort((a, b) => (a.name || '').localeCompare(b.name || ''));
  }, [activitiesById, selectedEvidence]);

  const isSelectedOwnerManager = Boolean(
    selectedEvidence &&
      user?.role === 'project_manager' &&
      Number(projectsById[selectedEvidence.project_id]?.created_by_id) === Number(user?.id)
  );

  async function handleEngineerRequestAnalysis(item) {
    if (!item) return;
    setRequestingAnalysis(true);
    setAnalysisStatus(null);
    try {
      const job = await requestEvidenceAnalysis(item.project_id, item.id, true);
      setAnalysisStatus({
        tone: job.status === 'completed' ? 'ok' : job.status === 'failed' ? 'error' : 'info',
        message:
          job.status === 'failed' && job.failure_reason
            ? `Analysis job #${job.id}: ${job.failure_reason}`
            : `Analysis job #${job.id} status: ${job.status}.`,
      });
    } catch (err) {
      setAnalysisStatus({
        tone: 'error',
        message: err.message || 'Unable to request analysis for this evidence.',
      });
    } finally {
      setRequestingAnalysis(false);
    }
  }

  return (
    <Panel>
      <PanelHeader
        title="Evidence Gallery & Verification Review"
        subtitle={
          isEngineer
            ? 'Review your own site evidence submissions and GPS verification records.'
            : 'Review construction photos, inspection videos, and geofence verification across your projects.'
        }
        actions={
          <div className="ev-gallery-header-badges">
            <Badge tone="on_track">{statusCounts.verified} Verified</Badge>
          </div>
        }
      />

      <PanelBody>
        {/* Compact 2-column filters on mobile */}
        <div className="ev-gallery-filters">
          <SelectInput
            label="Project"
            value={filterProjectId}
            disabled={projects.length === 0}
            onChange={(event) => {
              setFilterProjectId(event.target.value);
              setFilterActivityId('all');
            }}
          >
            <option value="all">All Projects ({projects.length})</option>
            {projects.map((proj) => (
              <option key={proj.id} value={proj.id}>
                {proj.name}
              </option>
            ))}
          </SelectInput>

          <SelectInput
            label="Activity"
            value={filterActivityId}
            disabled={activityOptions.length === 0}
            onChange={(event) => setFilterActivityId(event.target.value)}
          >
            <option value="all">All Activities</option>
            {activityOptions.map((act) => (
              <option key={act.id} value={act.id}>
                {filterProjectId === 'all' && act.projectName
                  ? `${act.projectName}: ${act.name}`
                  : act.name}
              </option>
            ))}
          </SelectInput>

          {!isEngineer && (
            <SelectInput
              label="Engineer"
              value={filterEngineerId}
              disabled={engineerOptions.length === 0}
              onChange={(event) => setFilterEngineerId(event.target.value)}
            >
              <option value="all">All Engineers</option>
              {engineerOptions.map((eng) => (
                <option key={eng.id} value={eng.id}>
                  {eng.label}
                </option>
              ))}
            </SelectInput>
          )}

          <SelectInput
            label="Verification"
            value={filterStatus}
            onChange={(event) => setFilterStatus(event.target.value)}
          >
            <option value="all">All ({statusCounts.all})</option>
            <option value="verified">Verified ({statusCounts.verified})</option>
            <option value="rejected">Rejected ({statusCounts.rejected})</option>
            <option value="unverified">Unverified ({statusCounts.unverified})</option>
          </SelectInput>

          <SelectInput
            label="Review"
            value={filterReviewStatus}
            onChange={(event) => setFilterReviewStatus(event.target.value)}
          >
            <option value="all">All Reviews</option>
            <option value="pending">Pending</option>
            <option value="approved">Approved</option>
            <option value="flagged">Flagged</option>
            <option value="reupload_requested">Re-upload Requested</option>
          </SelectInput>
        </div>

        {loadError && (
          <div className="evidence-alert evidence-alert--delayed" role="alert">
            <span>{loadError}</span>
            <Button variant="secondary" size="sm" onClick={loadGalleryData}>
              Retry
            </Button>
          </div>
        )}

        {loading ? (
          <p className="evidence-empty">Loading construction evidence gallery...</p>
        ) : filteredItems.length === 0 ? (
          <div className="evidence-empty">
            <p>
              {items.length === 0
                ? 'No evidence submissions recorded for the selected project yet.'
                : 'No evidence matches the current project, activity, engineer, or verification filter.'}
            </p>
          </div>
        ) : (
          <div className="ev-gallery-grid">
            {filteredItems.map((item) => {
              const statusNorm = normalizeVerificationStatus(
                item.location_verification_status
              );
              return (
                <button
                  key={item.id}
                  type="button"
                  className="ev-gallery-card"
                  onClick={() => openEvidenceDetail(item)}
                >
                  <AuthenticatedMedia
                    projectId={item.project_id}
                    evidenceId={item.id}
                    mediaType={item.media_type}
                    alt={`${getProjectName(item.project_id)} — ${getActivityName(item.activity_id)}`}
                    filename={item.original_filename}
                    mode="thumb"
                  />

                  <div className="ev-gallery-card__body">
                    <div className="ev-gallery-card__top">
                      <Badge tone={verificationTone(statusNorm)}>
                        <PinIcon size={10} />
                        <span>{verificationLabel(statusNorm)}</span>
                      </Badge>
                      <span className="ev-gallery-card__acc mono">
                        {item.gps_accuracy_meters !== null &&
                        item.gps_accuracy_meters !== undefined
                          ? `±${item.gps_accuracy_meters}m`
                          : '±—'}
                      </span>
                    </div>

                    <strong className="ev-gallery-card__project">
                      {getProjectName(item.project_id)}
                    </strong>
                    <span className="ev-gallery-card__activity">
                      {getActivityName(item.activity_id)}
                    </span>

                    <div className="ev-gallery-card__review-row">
                      <Badge tone={reviewStatusTone(item.review_status)}>
                        {reviewStatusLabel(item.review_status)}
                      </Badge>
                      {item.review_notes && (
                        <span className="ev-gallery-card__note-flag mono">Feedback</span>
                      )}
                    </div>

                    <div className="ev-gallery-card__footer mono">
                      <span>{getEngineerName(item.uploaded_by_id)}</span>
                      <span>
                        {new Date(item.uploaded_at || item.captured_at).toLocaleDateString()}
                      </span>
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </PanelBody>

      {/* Evidence Detail Modal */}
      <Modal
        open={Boolean(selectedEvidence)}
        onClose={() => setSelectedEvidence(null)}
        title={selectedEvidence?.original_filename || 'Evidence Detail'}
        subtitle={
          selectedEvidence
            ? `${getProjectName(selectedEvidence.project_id)} · ${getActivityName(selectedEvidence.activity_id)}`
            : ''
        }
        footer={
          <>
            {isEngineer && selectedEvidence && (
              <>
                {(selectedEvidence.review_status === 'flagged' ||
                  selectedEvidence.review_status === 'reupload_requested') &&
                  onRequestReplacementUpload && (
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={() => {
                        const target = selectedEvidence;
                        setSelectedEvidence(null);
                        onRequestReplacementUpload(target);
                      }}
                    >
                      Upload Replacement
                    </Button>
                  )}
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={requestingAnalysis}
                  onClick={() => handleEngineerRequestAnalysis(selectedEvidence)}
                >
                  {requestingAnalysis ? 'Requesting...' : 'Request Analysis'}
                </Button>
              </>
            )}
            <Button variant="secondary" size="sm" onClick={() => setSelectedEvidence(null)}>
              Close
            </Button>
          </>
        }
      >
        {selectedEvidence && (
          <div className="ev-detail-modal">
            {analysisStatus && (
              <div
                className={`evidence-alert ${
                  analysisStatus.tone === 'error'
                    ? 'evidence-alert--delayed'
                    : 'evidence-alert--at_risk'
                }`}
                role="status"
              >
                <span>{analysisStatus.message}</span>
              </div>
            )}
            <AuthenticatedMedia
              projectId={selectedEvidence.project_id}
              evidenceId={selectedEvidence.id}
              mediaType={selectedEvidence.media_type}
              alt={selectedEvidence.original_filename}
              filename={selectedEvidence.original_filename}
              mode="detail"
            />

            <div className="ev-detail-status-bar">
              <div>
                <span className="evidence-site-summary__label">GPS Verification</span>
                <strong>{verificationLabel(selectedEvidence.location_verification_status)}</strong>
              </div>
              <Badge tone={verificationTone(selectedEvidence.location_verification_status)}>
                {verificationLabel(selectedEvidence.location_verification_status)}
              </Badge>
            </div>

            <div className="ev-detail-grid">
              <div className="ev-detail-cell">
                <span className="evidence-site-summary__label">Project</span>
                <span className="ev-detail-cell__val">
                  {getProjectName(selectedEvidence.project_id)}
                </span>
              </div>
              <div className="ev-detail-cell">
                <span className="evidence-site-summary__label">Activity</span>
                <span className="ev-detail-cell__val">
                  {getActivityName(selectedEvidence.activity_id)}
                </span>
              </div>
              <div className="ev-detail-cell">
                <span className="evidence-site-summary__label">Submitted By</span>
                <span className="ev-detail-cell__val">
                  {getEngineerName(selectedEvidence.uploaded_by_id)}
                </span>
              </div>
              <div className="ev-detail-cell">
                <span className="evidence-site-summary__label">Submission Date</span>
                <span className="ev-detail-cell__val mono">
                  {formatTimestamp(selectedEvidence.uploaded_at)}
                </span>
              </div>
              <div className="ev-detail-cell">
                <span className="evidence-site-summary__label">GPS Accuracy</span>
                <span className="ev-detail-cell__val mono">
                  {selectedEvidence.gps_accuracy_meters !== null &&
                  selectedEvidence.gps_accuracy_meters !== undefined
                    ? `±${selectedEvidence.gps_accuracy_meters} m`
                    : 'N/A'}
                </span>
              </div>
              <div className="ev-detail-cell">
                <span className="evidence-site-summary__label">Verification Time</span>
                <span className="ev-detail-cell__val mono">
                  {formatTimestamp(selectedEvidence.verified_at)}
                </span>
              </div>
              <div className="ev-detail-cell">
                <span className="evidence-site-summary__label">Coordinates</span>
                <span className="ev-detail-cell__val mono">
                  {selectedEvidence.latitude !== null && selectedEvidence.longitude !== null
                    ? `${selectedEvidence.latitude.toFixed(5)}, ${selectedEvidence.longitude.toFixed(5)}`
                    : 'N/A'}
                </span>
              </div>
              <div className="ev-detail-cell">
                <span className="evidence-site-summary__label">Site Distance / Size</span>
                <span className="ev-detail-cell__val mono">
                  {selectedEvidence.distance_meters !== null
                    ? `${selectedEvidence.distance_meters} m`
                    : '—'}{' '}
                  · {formatBytes(selectedEvidence.file_size)}
                </span>
              </div>
            </div>

            {/* Review Feedback Summary */}
            <div className="ev-review-box">
              <div className="ev-review-box__head">
                <div>
                  <span className="evidence-site-summary__label">Manager Review</span>
                  <strong>{reviewStatusLabel(selectedEvidence.review_status)}</strong>
                </div>
                <Badge tone={reviewStatusTone(selectedEvidence.review_status)}>
                  {reviewStatusLabel(selectedEvidence.review_status)}
                </Badge>
              </div>
              {selectedEvidence.review_notes && (
                <p className="ev-review-box__notes">{selectedEvidence.review_notes}</p>
              )}
              {selectedEvidence.reviewed_at && (
                <span className="ev-review-box__meta mono">
                  Last reviewed: {formatTimestamp(selectedEvidence.reviewed_at)}
                </span>
              )}
            </div>

            {/* Advisory AI Mismatch Warning (Manager only) */}
            {reviewData?.ai_advisory?.has_analysis && (
              <div
                className={`ev-advisory-box ${
                  reviewData.ai_advisory.mismatch_detected ? 'ev-advisory-box--warn' : ''
                }`}
              >
                <div className="ev-advisory-box__head">
                  <span className="mono">
                    {reviewData.ai_advisory.mismatch_detected
                      ? 'Advisory AI Mismatch Warning'
                      : 'Advisory AI Check'}
                  </span>
                  <Badge
                    tone={reviewData.ai_advisory.mismatch_detected ? 'at_risk' : 'neutral'}
                  >
                    Advisory Only
                  </Badge>
                </div>
                <p className="ev-advisory-box__text">{reviewData.ai_advisory.advisory_note}</p>
              </div>
            )}

            {reviewNotice && (
              <div className="evidence-alert evidence-alert--at_risk" role="status">
                <span>{reviewNotice}</span>
              </div>
            )}
            {reviewError && (
              <div className="evidence-alert evidence-alert--delayed" role="alert">
                <span>{reviewError}</span>
              </div>
            )}

            {/* Manager Review & Reassignment Controls */}
            {isSelectedOwnerManager && (
              <div className="ev-review-controls">
                <TextArea
                  label="Review Notes (visible to engineer)"
                  rows={2}
                  maxLength={2000}
                  placeholder="Add verification notes or re-upload instructions..."
                  value={reviewNotes}
                  onChange={(event) => setReviewNotes(event.target.value)}
                />
                <div className="ev-review-actions">
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    disabled={submittingReview}
                    onClick={() => handleReviewDecision('approved')}
                  >
                    Approve
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={submittingReview}
                    onClick={() => handleReviewDecision('flagged')}
                  >
                    Flag
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={submittingReview}
                    onClick={() => handleReviewDecision('reupload_requested')}
                  >
                    Request Re-upload
                  </Button>
                </div>

                {selectedProjectActivities.length > 1 && (
                  <div className="ev-reassign-box">
                    <SelectInput
                      label="Reassign Activity (same project)"
                      value={reassignActivityId}
                      onChange={(event) => setReassignActivityId(event.target.value)}
                    >
                      {selectedProjectActivities.map((act) => (
                        <option key={act.id} value={String(act.id)}>
                          {act.name}
                        </option>
                      ))}
                    </SelectInput>
                    <TextArea
                      label="Reassignment Reason (optional)"
                      rows={1}
                      maxLength={500}
                      placeholder="Reason for moving evidence to another activity..."
                      value={reassignNotes}
                      onChange={(event) => setReassignNotes(event.target.value)}
                    />
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={
                        submittingReassign ||
                        !reassignActivityId ||
                        String(reassignActivityId) === String(selectedEvidence.activity_id)
                      }
                      onClick={handleReassignActivity}
                    >
                      {submittingReassign ? 'Reassigning...' : 'Reassign Activity'}
                    </Button>
                  </div>
                )}
              </div>
            )}

            {/* Review Audit History */}
            <div className="ev-review-history">
              <span className="evidence-site-summary__label">
                Review &amp; Audit History
              </span>
              {loadingReview ? (
                <p className="ev-review-history__empty">Loading review history...</p>
              ) : !reviewData?.history?.length ? (
                <p className="ev-review-history__empty">No review actions recorded yet.</p>
              ) : (
                <ul className="ev-review-history__list">
                  {reviewData.history.map((ev) => (
                    <li key={ev.id} className="ev-review-history__item">
                      <div className="ev-review-history__top">
                        <strong>
                          {ev.action_type === 'reassign_activity'
                            ? `Reassigned: ${getActivityName(ev.previous_activity_id)} → ${getActivityName(ev.new_activity_id)}`
                            : `Status: ${reviewStatusLabel(ev.previous_review_status)} → ${reviewStatusLabel(ev.new_review_status)}`}
                        </strong>
                        <span className="mono">{formatTimestamp(ev.created_at)}</span>
                      </div>
                      {ev.notes && <p className="ev-review-history__notes">{ev.notes}</p>}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}
      </Modal>
    </Panel>
  );
}
