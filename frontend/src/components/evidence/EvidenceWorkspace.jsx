import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';
import {
  fetchProjectActivities,
  fetchProjectEvidence,
  fetchProjectsForUser,
  uploadGeofencedEvidence,
} from '../../services/apiClient';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { CheckShieldIcon, PinIcon } from '../ui/Icons';
import { SelectInput } from '../ui/Input';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import './EvidenceWorkspace.css';

function formatTimestamp(isoString) {
  if (!isoString) return 'N/A';
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  return date.toLocaleString();
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function verificationTone(status) {
  if (status === 'verified') return 'on_track';
  if (status === 'rejected' || status === 'outside_geofence') return 'delayed';
  if (status === 'unverified') return 'at_risk';
  return 'neutral';
}

function verificationLabel(status) {
  if (status === 'verified') return 'Verified';
  if (status === 'rejected' || status === 'outside_geofence') return 'Rejected';
  if (status === 'unverified') return 'Unverified';
  return status || 'Pending';
}

export function EvidenceWorkspace() {
  const [searchParams] = useSearchParams();
  const { user, isAuthenticated } = useAuthSession();
  const isEngineer = user?.role === 'site_engineer';

  const cameraInputRef = useRef(null);
  const fileInputRef = useRef(null);

  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState(
    searchParams.get('projectId') || ''
  );
  const [activities, setActivities] = useState([]);
  const [selectedActivityId, setSelectedActivityId] = useState('');
  const [evidenceItems, setEvidenceItems] = useState([]);
  const [statusFilter, setStatusFilter] = useState('');
  const [loadingWorkspace, setLoadingWorkspace] = useState(false);
  const [workspaceError, setWorkspaceError] = useState('');

  // Engineer media + captured_at state
  const [selectedFile, setSelectedFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState('');
  const [capturedAt, setCapturedAt] = useState('');

  // Device Geolocation API state (never manually editable by engineers)
  const [gpsState, setGpsState] = useState({
    status: 'idle', // 'idle' | 'requesting' | 'captured' | 'permission_denied' | 'gps_unavailable'
    latitude: null,
    longitude: null,
    accuracyMeters: null,
    capturedAt: null,
    message: '',
  });

  // Authoritative backend verification result state
  const [submitting, setSubmitting] = useState(false);
  const [submissionOutcome, setSubmissionOutcome] = useState(null);

  const selectedProject = useMemo(
    () => projects.find((item) => String(item.id) === String(selectedProjectId)) || null,
    [projects, selectedProjectId]
  );

  const activityNameMap = useMemo(() => {
    const map = {};
    activities.forEach((act) => {
      map[act.id] = act.name;
    });
    return map;
  }, [activities]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const loadProjects = useCallback(async () => {
    if (!isAuthenticated || !user?.role) return;
    setLoadingWorkspace(true);
    setWorkspaceError('');
    try {
      const list = await fetchProjectsForUser(user.role);
      const normalized = Array.isArray(list) ? list : [];
      setProjects(normalized);
      if (normalized.length > 0) {
        const paramId = searchParams.get('projectId');
        const hasMatch = normalized.some((item) => String(item.id) === String(paramId));
        setSelectedProjectId((prev) => {
          if (hasMatch) return String(paramId);
          if (prev && normalized.some((item) => String(item.id) === String(prev))) {
            return prev;
          }
          return String(normalized[0].id);
        });
      }
    } catch (error) {
      setWorkspaceError(error.message || 'Unable to load projects.');
    } finally {
      setLoadingWorkspace(false);
    }
  }, [isAuthenticated, user?.role, searchParams]);

  useEffect(() => {
    loadProjects();
  }, [loadProjects]);

  const loadProjectDetails = useCallback(async () => {
    if (!isAuthenticated || !selectedProjectId) {
      setActivities([]);
      setEvidenceItems([]);
      return;
    }
    setWorkspaceError('');
    try {
      const [actList, evList] = await Promise.all([
        fetchProjectActivities(selectedProjectId),
        fetchProjectEvidence(selectedProjectId, {
          locationVerificationStatus: statusFilter || undefined,
        }),
      ]);
      const nextActivities = Array.isArray(actList) ? actList : [];
      setActivities(nextActivities);
      setSelectedActivityId((prev) => {
        if (prev && nextActivities.some((a) => String(a.id) === String(prev))) {
          return prev;
        }
        return nextActivities.length > 0 ? String(nextActivities[0].id) : '';
      });
      setEvidenceItems(Array.isArray(evList) ? evList : []);
    } catch (error) {
      setWorkspaceError(error.message || 'Unable to load project activities or evidence.');
    }
  }, [isAuthenticated, selectedProjectId, statusFilter]);

  useEffect(() => {
    loadProjectDetails();
  }, [loadProjectDetails]);

  const requestDeviceGps = useCallback(() => {
    return new Promise((resolve) => {
      if (typeof navigator === 'undefined' || !navigator.geolocation) {
        const failed = {
          status: 'gps_unavailable',
          latitude: null,
          longitude: null,
          accuracyMeters: null,
          capturedAt: new Date().toISOString(),
          message: 'Device GPS is unavailable in this browser or environment.',
        };
        setGpsState(failed);
        resolve(failed);
        return;
      }

      setGpsState((prev) => ({
        ...prev,
        status: 'requesting',
        message: 'Requesting device location permission and GPS accuracy...',
      }));

      navigator.geolocation.getCurrentPosition(
        (position) => {
          const captured = {
            status: 'captured',
            latitude: position.coords.latitude,
            longitude: position.coords.longitude,
            accuracyMeters: Number(position.coords.accuracy?.toFixed(2) ?? 0),
            capturedAt: new Date(position.timestamp || Date.now()).toISOString(),
            message: 'Device GPS coordinates and reported accuracy captured.',
          };
          setGpsState(captured);
          resolve(captured);
        },
        (err) => {
          if (err.code === 1) {
            const denied = {
              status: 'permission_denied',
              latitude: null,
              longitude: null,
              accuracyMeters: null,
              capturedAt: new Date().toISOString(),
              message:
                'Location permission denied. Enable location access for SiteSightAI and tap Retry GPS.',
            };
            setGpsState(denied);
            resolve(denied);
            return;
          }
          const unavailable = {
            status: 'gps_unavailable',
            latitude: null,
            longitude: null,
            accuracyMeters: null,
            capturedAt: new Date().toISOString(),
            message:
              err.code === 3
                ? 'GPS request timed out before acquiring a fix. Move outdoors and retry.'
                : 'GPS position is unavailable. Turn on device location services and retry.',
          };
          setGpsState(unavailable);
          resolve(unavailable);
        },
        {
          enableHighAccuracy: true,
          timeout: 12000,
          maximumAge: 0,
        }
      );
    });
  }, []);

  function handleSelectMediaFile(event) {
    const file = event.target.files?.[0];
    if (!file) return;

    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setSelectedFile(file);
    setCapturedAt(new Date(file.lastModified || Date.now()).toISOString());
    setSubmissionOutcome(null);

    if (file.type.startsWith('image/')) {
      setPreviewUrl(URL.createObjectURL(file));
    } else {
      setPreviewUrl('');
    }

    if (gpsState.status === 'idle') {
      requestDeviceGps();
    }
  }

  async function handleSubmitEvidence(event) {
    event.preventDefault();
    setSubmissionOutcome(null);

    if (!selectedProjectId) {
      setSubmissionOutcome({
        status: 'unverified',
        title: 'Project required',
        message: 'Select an assigned project before submitting evidence.',
      });
      return;
    }
    if (!selectedActivityId) {
      setSubmissionOutcome({
        status: 'unverified',
        title: 'Activity required',
        message: 'Select the activity associated with this construction evidence.',
      });
      return;
    }
    if (!selectedFile) {
      setSubmissionOutcome({
        status: 'unverified',
        title: 'Media required',
        message: 'Capture a construction site photo or choose a photo/video file first.',
      });
      return;
    }

    let currentGps = gpsState;
    if (currentGps.status !== 'captured') {
      currentGps = await requestDeviceGps();
    }

    if (currentGps.status === 'permission_denied' || currentGps.status === 'gps_unavailable') {
      setSubmissionOutcome({
        status: 'unverified',
        errorCode: currentGps.status,
        title:
          currentGps.status === 'permission_denied'
            ? 'Unverified: Location Permission Denied'
            : 'Unverified: GPS Unavailable',
        message: currentGps.message,
        verifiedAt: currentGps.capturedAt,
        projectName: selectedProject?.name,
        activityName: activityNameMap[Number(selectedActivityId)],
      });
      return;
    }

    const formData = new FormData();
    formData.append('activity_id', String(selectedActivityId));
    formData.append('captured_at', capturedAt || new Date().toISOString());
    formData.append('latitude', String(currentGps.latitude));
    formData.append('longitude', String(currentGps.longitude));
    formData.append('gps_accuracy_meters', String(currentGps.accuracyMeters));
    formData.append('file', selectedFile);

    setSubmitting(true);
    try {
      const saved = await uploadGeofencedEvidence(selectedProjectId, formData);
      setSubmissionOutcome({
        status: saved.location_verification_status,
        title: 'Verified & Uploaded',
        message: `Evidence accepted within the ${selectedProject?.geofence_radius_meters ?? 100}m site geofence.`,
        latitude: saved.latitude,
        longitude: saved.longitude,
        gpsAccuracyMeters: saved.gps_accuracy_meters,
        distanceMeters: saved.distance_meters,
        geofenceRadiusMeters: selectedProject?.geofence_radius_meters ?? null,
        verifiedAt: saved.verified_at,
        projectName: selectedProject?.name,
        activityName: activityNameMap[saved.activity_id],
        filename: saved.original_filename,
      });
      setSelectedFile(null);
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
        setPreviewUrl('');
      }
      if (cameraInputRef.current) cameraInputRef.current.value = '';
      if (fileInputRef.current) fileInputRef.current.value = '';
      await loadProjectDetails();
    } catch (error) {
      const detail = error.detail && typeof error.detail === 'object' ? error.detail : null;
      const status = detail?.verification_status || (error.isNetworkError ? 'network_error' : 'unverified');
      const titleMap = {
        rejected: 'Rejected: Outside Site Geofence',
        unverified: 'Unverified: Cannot Confirm Site Location',
        network_error: 'Upload Failed: Network Error',
      };
      setSubmissionOutcome({
        status,
        errorCode: detail?.error_code || null,
        title: titleMap[status] || 'Submission Rejected',
        message: error.message,
        latitude: detail?.latitude ?? currentGps.latitude,
        longitude: detail?.longitude ?? currentGps.longitude,
        gpsAccuracyMeters: detail?.gps_accuracy_meters ?? currentGps.accuracyMeters,
        distanceMeters: detail?.distance_meters ?? null,
        geofenceRadiusMeters: detail?.geofence_radius_meters ?? selectedProject?.geofence_radius_meters ?? null,
        verifiedAt: detail?.verified_at ?? new Date().toISOString(),
        projectName: selectedProject?.name,
        activityName: activityNameMap[Number(selectedActivityId)],
      });
    } finally {
      setSubmitting(false);
    }
  }

  if (!isAuthenticated) {
    return (
      <Panel>
        <PanelHeader
          title="Geofenced Construction Evidence"
          subtitle="Sign in as a Site Engineer to capture GPS-verified site evidence, or as a Project Manager to inspect verification results."
          actions={<Badge tone="blueprint">Auth Required</Badge>}
        />
        <PanelBody>
          <div className="evidence-auth-gate">
            <p className="evidence-auth-gate__copy">
              Location-verified uploads require an authenticated SiteSightAI field session.
            </p>
            <div className="evidence-auth-gate__actions">
              <Link to="/login">
                <Button variant="primary" size="sm">
                  Sign in
                </Button>
              </Link>
              <Link to="/register">
                <Button variant="secondary" size="sm">
                  Create Account
                </Button>
              </Link>
            </div>
          </div>
        </PanelBody>
      </Panel>
    );
  }

  const siteConfigured =
    selectedProject &&
    selectedProject.site_latitude !== null &&
    selectedProject.site_longitude !== null;

  return (
    <div className="evidence-workspace">
      <Panel>
        <PanelHeader
          title="Geofenced Evidence Submission"
          subtitle={
            isEngineer
              ? 'Select an assigned project and activity, capture site media, and verify location inside the project geofence.'
              : 'Inspect location verification audit results across your owned construction sites.'
          }
          actions={
            <Badge tone="on_track">
              {isEngineer ? 'Site Engineer' : 'Manager Audit View'}
            </Badge>
          }
        />

        <PanelBody>
          {workspaceError && (
            <div className="evidence-alert evidence-alert--delayed" role="alert">
              <span>{workspaceError}</span>
              <Button variant="secondary" size="sm" onClick={loadProjects}>
                Retry
              </Button>
            </div>
          )}

          <div className="evidence-selectors">
            <SelectInput
              label={isEngineer ? 'Assigned Project' : 'Project'}
              value={selectedProjectId}
              disabled={loadingWorkspace || projects.length === 0}
              onChange={(event) => {
                setSelectedProjectId(event.target.value);
                setSubmissionOutcome(null);
              }}
            >
              {projects.length === 0 ? (
                <option value="">No projects available</option>
              ) : (
                projects.map((proj) => (
                  <option key={proj.id} value={proj.id}>
                    {proj.name}
                  </option>
                ))
              )}
            </SelectInput>

            {isEngineer && (
              <SelectInput
                label="Construction Activity"
                value={selectedActivityId}
                disabled={activities.length === 0}
                onChange={(event) => {
                  setSelectedActivityId(event.target.value);
                  setSubmissionOutcome(null);
                }}
              >
                {activities.length === 0 ? (
                  <option value="">No activities in project</option>
                ) : (
                  activities.map((act) => (
                    <option key={act.id} value={act.id}>
                      {act.name}
                    </option>
                  ))
                )}
              </SelectInput>
            )}
          </div>

          {selectedProject && (
            <div className="evidence-site-summary">
              <div>
                <span className="evidence-site-summary__label">Site Location</span>
                <span className="evidence-site-summary__val">
                  {selectedProject.location || 'Address not specified'}
                </span>
              </div>
              <div>
                <span className="evidence-site-summary__label">Configured Geofence</span>
                <span className="evidence-site-summary__val mono">
                  {siteConfigured
                    ? `${selectedProject.geofence_radius_meters} m radius`
                    : 'Not configured'}
                </span>
              </div>
            </div>
          )}

          {selectedProject && !siteConfigured && (
            <div className="evidence-alert evidence-alert--at_risk" role="status">
              <span>
                Project site location is not yet configured. A Project Manager must drop the site
                pin and set the geofence before uploads can be verified.
              </span>
              {!isEngineer && (
                <Link to="/app/projects">
                  <Button variant="secondary" size="sm">
                    Configure Site
                  </Button>
                </Link>
              )}
            </div>
          )}

          {isEngineer && (
            <form className="evidence-upload-form" onSubmit={handleSubmitEvidence}>
              <div className="evidence-media-capture">
                <input
                  ref={cameraInputRef}
                  type="file"
                  accept="image/*"
                  capture="environment"
                  className="evidence-hidden-input"
                  aria-label="Capture photo with camera"
                  onChange={handleSelectMediaFile}
                />
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/jpeg,image/png,image/webp,video/mp4,video/quicktime,video/webm"
                  className="evidence-hidden-input"
                  aria-label="Select photo or video file"
                  onChange={handleSelectMediaFile}
                />

                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  onClick={() => cameraInputRef.current?.click()}
                >
                  Take Site Photo
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => fileInputRef.current?.click()}
                >
                  Choose Photo / Video
                </Button>
              </div>

              {selectedFile && (
                <div className="evidence-selected-file">
                  {previewUrl && (
                    <img
                      src={previewUrl}
                      alt="Selected construction evidence preview"
                      className="evidence-selected-file__thumb"
                    />
                  )}
                  <div className="evidence-selected-file__meta">
                    <strong>{selectedFile.name}</strong>
                    <span className="mono">
                      {selectedFile.type || 'media'} · {formatBytes(selectedFile.size)}
                    </span>
                    <span className="mono">Captured: {formatTimestamp(capturedAt)}</span>
                  </div>
                </div>
              )}

              <div className="evidence-gps-box">
                <div className="evidence-gps-box__head">
                  <div className="evidence-gps-box__title">
                    <PinIcon size={14} />
                    <span>Live Device GPS Verification</span>
                  </div>
                  <Badge
                    tone={
                      gpsState.status === 'captured'
                        ? 'blueprint'
                        : gpsState.status === 'permission_denied' ||
                            gpsState.status === 'gps_unavailable'
                          ? 'at_risk'
                          : 'neutral'
                    }
                  >
                    {gpsState.status === 'captured'
                      ? 'GPS Locked'
                      : gpsState.status === 'requesting'
                        ? 'Locating...'
                        : gpsState.status === 'idle'
                          ? 'Awaiting GPS'
                          : 'Unverified'}
                  </Badge>
                </div>

                {gpsState.status === 'captured' ? (
                  <div className="evidence-gps-box__grid mono">
                    <div>
                      <span className="evidence-site-summary__label">Captured Position</span>
                      <span>
                        {gpsState.latitude.toFixed(6)}, {gpsState.longitude.toFixed(6)}
                      </span>
                    </div>
                    <div>
                      <span className="evidence-site-summary__label">Reported Accuracy</span>
                      <span>±{gpsState.accuracyMeters} m</span>
                    </div>
                  </div>
                ) : (
                  <p className="evidence-gps-box__msg">
                    {gpsState.message ||
                      'Tap "Acquire GPS" or submit to automatically capture live device coordinates and reported GPS accuracy.'}
                  </p>
                )}

                {gpsState.status === 'captured' && gpsState.accuracyMeters > 75 && (
                  <p className="evidence-gps-box__warn">
                    Reported GPS accuracy (±{gpsState.accuracyMeters}m) may be too coarse for a
                    100m geofence. Move outdoors and refresh GPS for a stronger fix.
                  </p>
                )}

                <div className="evidence-gps-box__actions">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => requestDeviceGps()}
                    disabled={gpsState.status === 'requesting'}
                  >
                    {gpsState.status === 'captured' ? 'Refresh GPS' : 'Acquire Device GPS'}
                  </Button>

                  <Button
                    type="submit"
                    variant="accent"
                    size="sm"
                    disabled={submitting || !siteConfigured}
                  >
                    <CheckShieldIcon size={14} />
                    <span>{submitting ? 'Verifying & Uploading...' : 'Verify & Submit Evidence'}</span>
                  </Button>
                </div>
              </div>
            </form>
          )}

          {submissionOutcome && (
            <div
              className={`evidence-outcome evidence-outcome--${submissionOutcome.status}`}
              role="status"
            >
              <div className="evidence-outcome__head">
                <strong>{submissionOutcome.title}</strong>
                <Badge tone={verificationTone(submissionOutcome.status)}>
                  {verificationLabel(submissionOutcome.status)}
                </Badge>
              </div>
              <p className="evidence-outcome__msg">{submissionOutcome.message}</p>

              <div className="evidence-outcome__audit mono">
                {submissionOutcome.projectName && (
                  <div>
                    <span className="evidence-site-summary__label">Project</span>
                    <span>{submissionOutcome.projectName}</span>
                  </div>
                )}
                {submissionOutcome.activityName && (
                  <div>
                    <span className="evidence-site-summary__label">Activity</span>
                    <span>{submissionOutcome.activityName}</span>
                  </div>
                )}
                {submissionOutcome.distanceMeters !== null &&
                  submissionOutcome.distanceMeters !== undefined && (
                    <div>
                      <span className="evidence-site-summary__label">Distance to Site</span>
                      <span>
                        {submissionOutcome.distanceMeters} m /{' '}
                        {submissionOutcome.geofenceRadiusMeters ?? '—'} m
                      </span>
                    </div>
                  )}
                {submissionOutcome.gpsAccuracyMeters !== null &&
                  submissionOutcome.gpsAccuracyMeters !== undefined && (
                    <div>
                      <span className="evidence-site-summary__label">GPS Accuracy</span>
                      <span>±{submissionOutcome.gpsAccuracyMeters} m</span>
                    </div>
                  )}
                {submissionOutcome.latitude !== null &&
                  submissionOutcome.latitude !== undefined && (
                    <div>
                      <span className="evidence-site-summary__label">Coordinates</span>
                      <span>
                        {Number(submissionOutcome.latitude).toFixed(5)},{' '}
                        {Number(submissionOutcome.longitude).toFixed(5)}
                      </span>
                    </div>
                  )}
                {submissionOutcome.verifiedAt && (
                  <div>
                    <span className="evidence-site-summary__label">Verified At</span>
                    <span>{formatTimestamp(submissionOutcome.verifiedAt)}</span>
                  </div>
                )}
              </div>

              {(submissionOutcome.status === 'unverified' ||
                submissionOutcome.status === 'network_error') && (
                <div className="evidence-outcome__retry">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => requestDeviceGps()}
                  >
                    Refresh GPS & Try Again
                  </Button>
                </div>
              )}
            </div>
          )}
        </PanelBody>
      </Panel>

      <Panel>
        <PanelHeader
          title="Verification Audit Log"
          subtitle="Accepted evidence submissions preserved with coordinates, GPS accuracy, and verification timestamps."
          actions={
            <select
              aria-label="Filter by verification status"
              className="evidence-filter-select"
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
            >
              <option value="">All statuses</option>
              <option value="verified">Verified</option>
              <option value="rejected">Rejected</option>
              <option value="unverified">Unverified</option>
            </select>
          }
        />

        <PanelBody>
          {evidenceItems.length === 0 ? (
            <p className="evidence-empty">
              No verified evidence submissions recorded for this project yet.
            </p>
          ) : (
            <div className="evidence-audit-list">
              {evidenceItems.map((item) => (
                <article key={item.id} className="evidence-audit-card">
                  <div className="evidence-audit-card__top">
                    <div>
                      <strong className="evidence-audit-card__name">
                        {item.original_filename}
                      </strong>
                      <span className="evidence-audit-card__sub">
                        {activityNameMap[item.activity_id] || `Activity #${item.activity_id}`} ·{' '}
                        {item.media_type}
                      </span>
                    </div>
                    <Badge tone={verificationTone(item.location_verification_status)}>
                      {verificationLabel(item.location_verification_status)}
                    </Badge>
                  </div>

                  <div className="evidence-audit-card__grid mono">
                    <div>
                      <span className="evidence-site-summary__label">Coordinates</span>
                      <span>
                        {item.latitude !== null && item.longitude !== null
                          ? `${item.latitude.toFixed(5)}, ${item.longitude.toFixed(5)}`
                          : 'N/A'}
                      </span>
                    </div>
                    <div>
                      <span className="evidence-site-summary__label">Distance / Accuracy</span>
                      <span>
                        {item.distance_meters !== null ? `${item.distance_meters} m` : '—'} ·{' '}
                        {item.gps_accuracy_meters !== null
                          ? `±${item.gps_accuracy_meters} m`
                          : '±—'}
                      </span>
                    </div>
                    <div>
                      <span className="evidence-site-summary__label">Captured</span>
                      <span>{formatTimestamp(item.captured_at)}</span>
                    </div>
                    <div>
                      <span className="evidence-site-summary__label">Verified At</span>
                      <span>{formatTimestamp(item.verified_at)}</span>
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )}
        </PanelBody>
      </Panel>
    </div>
  );
}
