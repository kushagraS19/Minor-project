import { useEffect, useMemo, useRef, useState } from 'react';
import { Button } from '../ui/Button';
import { PinIcon } from '../ui/Icons';
import { TextInput } from '../ui/Input';
import './SiteLocationMapPicker.css';

const TILE_SIZE = 256;
const DEFAULT_CENTER = { lat: 28.6139, lon: 77.2090 };
const MIN_ZOOM = 12;
const MAX_ZOOM = 18;

function clampLatitude(lat) {
  return Math.max(-85.0511, Math.min(85.0511, lat));
}

function wrapLongitude(lon) {
  let wrapped = lon;
  while (wrapped > 180) wrapped -= 360;
  while (wrapped < -180) wrapped += 360;
  return wrapped;
}

function latLngToWorldPx(lat, lon, zoom) {
  const scale = TILE_SIZE * 2 ** zoom;
  const clampedLat = clampLatitude(lat);
  const sinLat = Math.sin((clampedLat * Math.PI) / 180);
  const x = ((lon + 180) / 360) * scale;
  const y = (0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI)) * scale;
  return { x, y };
}

function worldPxToLatLng(px, py, zoom) {
  const scale = TILE_SIZE * 2 ** zoom;
  const lon = wrapLongitude((px / scale) * 360 - 180);
  const n = Math.PI - (2 * Math.PI * py) / scale;
  const lat = (180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
  return { lat, lon };
}

function metersPerPixel(lat, zoom) {
  return (156543.03392 * Math.cos((clampLatitude(lat) * Math.PI) / 180)) / 2 ** zoom;
}

export function SiteLocationMapPicker({
  latitude,
  longitude,
  radiusMeters = 100,
  onChangeCoordinates,
}) {
  const canvasRef = useRef(null);
  const hasPin = Number.isFinite(latitude) && Number.isFinite(longitude);
  const [zoom, setZoom] = useState(16);
  const [viewCenter, setViewCenter] = useState(() => ({
    lat: hasPin ? latitude : DEFAULT_CENTER.lat,
    lon: hasPin ? longitude : DEFAULT_CENTER.lon,
  }));
  const [viewportSize, setViewportSize] = useState({ width: 340, height: 220 });
  const [gpsLoading, setGpsLoading] = useState(false);
  const [gpsError, setGpsError] = useState('');
  const [tilesUnavailable, setTilesUnavailable] = useState(false);

  useEffect(() => {
    if (Number.isFinite(latitude) && Number.isFinite(longitude)) {
      setViewCenter({ lat: latitude, lon: longitude });
    }
  }, [latitude, longitude]);

  useEffect(() => {
    const el = canvasRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect;
      if (rect && rect.width > 0 && rect.height > 0) {
        setViewportSize({ width: rect.width, height: rect.height });
      }
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const tiles = useMemo(() => {
    const centerPx = latLngToWorldPx(viewCenter.lat, viewCenter.lon, zoom);
    const maxTile = 2 ** zoom;
    const originX = centerPx.x - viewportSize.width / 2;
    const originY = centerPx.y - viewportSize.height / 2;
    const startTileX = Math.floor(originX / TILE_SIZE);
    const endTileX = Math.floor((originX + viewportSize.width) / TILE_SIZE);
    const startTileY = Math.floor(originY / TILE_SIZE);
    const endTileY = Math.floor((originY + viewportSize.height) / TILE_SIZE);

    const list = [];
    for (let tx = startTileX; tx <= endTileX; tx += 1) {
      for (let ty = startTileY; ty <= endTileY; ty += 1) {
        if (ty < 0 || ty >= maxTile) continue;
        const wrappedX = ((tx % maxTile) + maxTile) % maxTile;
        list.push({
          key: `${zoom}-${tx}-${ty}`,
          left: tx * TILE_SIZE - originX,
          top: ty * TILE_SIZE - originY,
          src: `https://tile.openstreetmap.org/${zoom}/${wrappedX}/${ty}.png`,
        });
      }
    }
    return list;
  }, [viewCenter.lat, viewCenter.lon, zoom, viewportSize.width, viewportSize.height]);

  const pinScreenPos = useMemo(() => {
    if (!hasPin) return null;
    const centerPx = latLngToWorldPx(viewCenter.lat, viewCenter.lon, zoom);
    const pinPx = latLngToWorldPx(latitude, longitude, zoom);
    return {
      left: viewportSize.width / 2 + (pinPx.x - centerPx.x),
      top: viewportSize.height / 2 + (pinPx.y - centerPx.y),
    };
  }, [hasPin, latitude, longitude, viewCenter.lat, viewCenter.lon, zoom, viewportSize]);

  const geofenceRadiusPx = useMemo(() => {
    const numericRadius = Number(radiusMeters);
    if (!hasPin || !Number.isFinite(numericRadius) || numericRadius <= 0) return 0;
    const mpp = metersPerPixel(latitude, zoom);
    return Math.max(8, Math.min(260, numericRadius / mpp));
  }, [hasPin, latitude, radiusMeters, zoom]);

  function handleCanvasClick(event) {
    const el = canvasRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const offsetX = event.clientX - rect.left - rect.width / 2;
    const offsetY = event.clientY - rect.top - rect.height / 2;
    const centerPx = latLngToWorldPx(viewCenter.lat, viewCenter.lon, zoom);
    const nextCoords = worldPxToLatLng(centerPx.x + offsetX, centerPx.y + offsetY, zoom);
    setGpsError('');
    onChangeCoordinates(
      Number(nextCoords.lat.toFixed(6)),
      Number(nextCoords.lon.toFixed(6))
    );
  }

  function handleUseCurrentGps() {
    if (typeof navigator === 'undefined' || !navigator.geolocation) {
      setGpsError('Browser geolocation is unavailable on this device.');
      return;
    }
    setGpsLoading(true);
    setGpsError('');
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const lat = Number(position.coords.latitude.toFixed(6));
        const lon = Number(position.coords.longitude.toFixed(6));
        setViewCenter({ lat, lon });
        onChangeCoordinates(lat, lon);
        setGpsLoading(false);
      },
      (err) => {
        if (err.code === 1) {
          setGpsError('Location permission denied. Tap anywhere on the map to set the site pin.');
        } else {
          setGpsError('Unable to read current GPS. Tap on the map to drop the site pin.');
        }
        setGpsLoading(false);
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 }
    );
  }

  return (
    <div className="site-map-picker">
      <div className="site-map-picker__toolbar">
        <span className="site-map-picker__instruction">
          Tap the map to drop the exact site pin
        </span>
        <div className="site-map-picker__controls">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={handleUseCurrentGps}
            disabled={gpsLoading}
          >
            <PinIcon size={13} />
            <span>{gpsLoading ? 'Locating...' : 'Use My GPS'}</span>
          </Button>
          <button
            type="button"
            className="site-map-picker__zoom-btn"
            aria-label="Zoom out map"
            onClick={() => setZoom((z) => Math.max(MIN_ZOOM, z - 1))}
            disabled={zoom <= MIN_ZOOM}
          >
            -
          </button>
          <button
            type="button"
            className="site-map-picker__zoom-btn"
            aria-label="Zoom in map"
            onClick={() => setZoom((z) => Math.min(MAX_ZOOM, z + 1))}
            disabled={zoom >= MAX_ZOOM}
          >
            +
          </button>
        </div>
      </div>

      <div
        ref={canvasRef}
        className="site-map-picker__canvas"
        role="application"
        aria-label="Interactive construction site map pin selector"
        onClick={handleCanvasClick}
      >
        <div className="site-map-picker__grid-fallback" />

        {!tilesUnavailable &&
          tiles.map((tile) => (
            <img
              key={tile.key}
              src={tile.src}
              alt=""
              draggable={false}
              className="site-map-picker__tile"
              style={{ left: `${tile.left}px`, top: `${tile.top}px` }}
              onError={() => setTilesUnavailable(true)}
            />
          ))}

        {pinScreenPos && (
          <>
            {geofenceRadiusPx > 0 && (
              <div
                className="site-map-picker__geofence-ring"
                style={{
                  left: `${pinScreenPos.left}px`,
                  top: `${pinScreenPos.top}px`,
                  width: `${geofenceRadiusPx * 2}px`,
                  height: `${geofenceRadiusPx * 2}px`,
                }}
              />
            )}
            <div
              className="site-map-picker__pin"
              style={{
                left: `${pinScreenPos.left}px`,
                top: `${pinScreenPos.top}px`,
              }}
              aria-label="Selected site location pin"
            >
              <PinIcon size={22} />
            </div>
          </>
        )}

        <div className="site-map-picker__hud mono">
          <span>Z{zoom}</span>
          <span>R={Number(radiusMeters) || 100}m</span>
          {tilesUnavailable && <span>Grid mode</span>}
        </div>
      </div>

      {gpsError && <p className="ui-field__error">{gpsError}</p>}

      <div className="site-map-picker__coords">
        <TextInput
          label="Site Latitude"
          type="number"
          step="0.000001"
          min="-90"
          max="90"
          placeholder="28.613900"
          value={hasPin ? String(latitude) : ''}
          onChange={(event) => {
            const val = event.target.value;
            if (val === '') {
              onChangeCoordinates(null, hasPin ? longitude : null);
              return;
            }
            const parsed = Number(val);
            if (Number.isFinite(parsed)) {
              onChangeCoordinates(parsed, hasPin ? longitude : DEFAULT_CENTER.lon);
            }
          }}
        />
        <TextInput
          label="Site Longitude"
          type="number"
          step="0.000001"
          min="-180"
          max="180"
          placeholder="77.209000"
          value={hasPin ? String(longitude) : ''}
          onChange={(event) => {
            const val = event.target.value;
            if (val === '') {
              onChangeCoordinates(hasPin ? latitude : null, null);
              return;
            }
            const parsed = Number(val);
            if (Number.isFinite(parsed)) {
              onChangeCoordinates(hasPin ? latitude : DEFAULT_CENTER.lat, parsed);
            }
          }}
        />
      </div>
    </div>
  );
}
