import { useState } from 'react';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { PlusIcon } from '../components/ui/Icons';
import { SelectInput, TextInput } from '../components/ui/Input';
import { Modal } from '../components/ui/Modal';
import { Panel, PanelBody, PanelHeader } from '../components/ui/Panel';
import { DataTable } from '../components/ui/Table';
import './WorkspaceModuleView.css';

export function WorkspaceModuleView({
  title,
  subtitle,
  actionLabel,
  filterPlaceholder = 'Filter records...',
  columns,
  emptyTitle,
  emptyDescription,
  modalTitle,
  modalSubtitle,
  modalFields = [],
}) {
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [modalOpen, setModalOpen] = useState(false);

  return (
    <div className="module-view">
      <Panel>
        <PanelHeader
          title={title}
          subtitle={subtitle}
          actions={
            <>
              <Badge tone="neutral">Backend Not Connected</Badge>
              {actionLabel && (
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => setModalOpen(true)}
                >
                  <PlusIcon size={14} />
                  <span>{actionLabel}</span>
                </Button>
              )}
            </>
          }
        />
        <PanelBody>
          <div className="module-toolbar">
            <TextInput
              aria-label="Filter table records"
              placeholder={filterPlaceholder}
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
            />
            <SelectInput
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
            >
              <option value="all">All statuses</option>
              <option value="on_track">On track</option>
              <option value="at_risk">At risk</option>
              <option value="delayed">Delayed</option>
            </SelectInput>
          </div>
        </PanelBody>

        <DataTable
          columns={columns}
          rows={[]}
          emptyTitle={emptyTitle}
          emptyDescription={emptyDescription}
        />
      </Panel>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={modalTitle || actionLabel}
        subtitle={modalSubtitle || 'Backend API submission will be wired in the next integration phase.'}
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setModalOpen(false)}>
              Close
            </Button>
            <Button variant="accent" size="sm" disabled>
              Submit (API Offline)
            </Button>
          </>
        }
      >
        <div className="module-modal-fields">
          {modalFields.map((field) =>
            field.type === 'select' ? (
              <SelectInput key={field.name} label={field.label} defaultValue="">
                <option value="" disabled>
                  {field.placeholder || 'Select an option'}
                </option>
                {(field.options || []).map((opt) => (
                  <option key={opt} value={opt}>
                    {opt}
                  </option>
                ))}
              </SelectInput>
            ) : (
              <TextInput
                key={field.name}
                label={field.label}
                placeholder={field.placeholder}
                type={field.type || 'text'}
              />
            )
          )}
        </div>
      </Modal>
    </div>
  );
}
