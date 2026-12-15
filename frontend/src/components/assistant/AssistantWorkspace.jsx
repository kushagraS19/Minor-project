import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuthSession } from '../../hooks/useAuthSession';
import {
  createProjectChatConversation,
  fetchProjectActivities,
  fetchProjectChatConversation,
  fetchProjectChatConversations,
  fetchProjectsForUser,
  sendProjectChatMessage,
} from '../../services/apiClient';
import {
  EvidenceInspectModal,
  formatLabel,
  formatTimestamp,
} from '../analysis/AnalysisDetailModals';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { SelectInput } from '../ui/Input';
import { Panel, PanelBody, PanelHeader } from '../ui/Panel';
import './AssistantWorkspace.css';

const SAMPLE_QUESTIONS = [
  'Which activities are delayed and why?',
  'Summarize verified evidence and progress so far.',
  'What work or documentation is currently missing?',
];

function getRecordTargetRoute(record) {
  switch (record.source_type) {
    case 'analysis_result':
    case 'analysis_job':
      return '/app/analysis';
    case 'progress_record':
      return '/app/progress';
    case 'delay_assessment':
      return '/app/delays';
    case 'evidence':
      return '/app/evidence';
    case 'project':
    case 'activity':
    case 'milestone':
    default:
      return `/app/projects/${record.project_id}`;
  }
}

export function AssistantWorkspace() {
  const { user, isAuthenticated } = useAuthSession();
  const isManager = user?.role === 'project_manager';

  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState('');
  const [activities, setActivities] = useState([]);
  const [selectedActivityId, setSelectedActivityId] = useState('');

  const [conversations, setConversations] = useState([]);
  const [activeConversationId, setActiveConversationId] = useState(null);
  const [messages, setMessages] = useState([]);

  const [draftMessage, setDraftMessage] = useState('');
  const [loadingProjects, setLoadingProjects] = useState(false);
  const [loadingConversations, setLoadingConversations] = useState(false);
  const [loadingThread, setLoadingThread] = useState(false);
  const [creatingConversation, setCreatingConversation] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');

  const [inspectEvidenceId, setInspectEvidenceId] = useState(null);
  const threadEndRef = useRef(null);

  const selectedProject = useMemo(
    () => projects.find((p) => String(p.id) === String(selectedProjectId)) || null,
    [projects, selectedProjectId]
  );

  const activeConversation = useMemo(
    () => conversations.find((c) => Number(c.id) === Number(activeConversationId)) || null,
    [conversations, activeConversationId]
  );

  const loadProjects = useCallback(async () => {
    if (!isAuthenticated || !isManager) return;
    setLoadingProjects(true);
    setError('');
    try {
      const list = await fetchProjectsForUser(user.role);
      const normalized = Array.isArray(list) ? list : [];
      setProjects(normalized);
      if (normalized.length > 0) {
        setSelectedProjectId((prev) =>
          prev && normalized.some((p) => String(p.id) === String(prev))
            ? prev
            : String(normalized[0].id)
        );
      } else {
        setSelectedProjectId('');
      }
    } catch (err) {
      setError(err.message || 'Unable to load projects.');
    } finally {
      setLoadingProjects(false);
    }
  }, [isAuthenticated, isManager, user?.role]);

  useEffect(() => {
    loadProjects();
  }, [loadProjects]);

  const loadConversationMessages = useCallback(async (projectId, conversationId) => {
    if (!projectId || !conversationId) {
      setMessages([]);
      return;
    }
    setLoadingThread(true);
    setError('');
    try {
      const detail = await fetchProjectChatConversation(projectId, conversationId);
      setMessages(Array.isArray(detail?.messages) ? detail.messages : []);
    } catch (err) {
      setError(err.message || 'Unable to load conversation messages.');
    } finally {
      setLoadingThread(false);
    }
  }, []);

  const loadProjectContext = useCallback(
    async (projectId) => {
      if (!projectId || !isAuthenticated || !isManager) {
        setActivities([]);
        setConversations([]);
        setActiveConversationId(null);
        setMessages([]);
        return;
      }
      setLoadingConversations(true);
      setError('');
      setSelectedActivityId('');
      try {
        const [activityList, convList] = await Promise.all([
          fetchProjectActivities(projectId),
          fetchProjectChatConversations(projectId),
        ]);
        const normalizedActivities = Array.isArray(activityList) ? activityList : [];
        const normalizedConvs = Array.isArray(convList) ? convList : [];
        setActivities(normalizedActivities);
        setConversations(normalizedConvs);

        if (normalizedConvs.length > 0) {
          const nextId = normalizedConvs[0].id;
          setActiveConversationId(nextId);
          await loadConversationMessages(projectId, nextId);
        } else {
          setActiveConversationId(null);
          setMessages([]);
        }
      } catch (err) {
        setError(err.message || 'Unable to load assistant conversations.');
      } finally {
        setLoadingConversations(false);
      }
    },
    [isAuthenticated, isManager, loadConversationMessages]
  );

  useEffect(() => {
    if (selectedProjectId) {
      loadProjectContext(selectedProjectId);
    }
  }, [selectedProjectId, loadProjectContext]);

  useEffect(() => {
    if (messages.length > 0) {
      threadEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }
  }, [messages.length, sending]);

  async function handleSelectConversation(convId) {
    if (!selectedProjectId || Number(convId) === Number(activeConversationId)) return;
    setActiveConversationId(convId);
    await loadConversationMessages(selectedProjectId, convId);
  }

  async function handleNewConversation() {
    if (!selectedProjectId || creatingConversation || sending) return;
    setCreatingConversation(true);
    setError('');
    try {
      const created = await createProjectChatConversation(selectedProjectId);
      setConversations((prev) => [created, ...prev]);
      setActiveConversationId(created.id);
      setMessages([]);
    } catch (err) {
      setError(err.message || 'Unable to create conversation.');
    } finally {
      setCreatingConversation(false);
    }
  }

  async function handleSendQuestion(event, quickPrompt = null) {
    if (event) event.preventDefault();
    const questionText = (quickPrompt !== null ? quickPrompt : draftMessage).trim();
    if (!questionText || !selectedProjectId || sending) return;

    setSending(true);
    setError('');
    try {
      let targetConversationId = activeConversationId;
      if (!targetConversationId) {
        const created = await createProjectChatConversation(selectedProjectId);
        targetConversationId = created.id;
        setConversations((prev) => [created, ...prev]);
        setActiveConversationId(created.id);
      }

      const turn = await sendProjectChatMessage(selectedProjectId, targetConversationId, {
        message: questionText,
        activityId: selectedActivityId ? Number(selectedActivityId) : null,
      });

      if (turn?.conversation) {
        setConversations((prev) => {
          const rest = prev.filter((c) => Number(c.id) !== Number(turn.conversation.id));
          return [turn.conversation, ...rest];
        });
      }
      setMessages((prev) => [...prev, turn.user_message, turn.assistant_message]);
      if (quickPrompt === null) {
        setDraftMessage('');
      }
    } catch (err) {
      setError(err.message || 'Unable to generate grounded response.');
    } finally {
      setSending(false);
    }
  }

  function handleComposerKeyDown(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      handleSendQuestion(null);
    }
  }

  return (
    <div className="assistant-workspace">
      <Panel>
        <PanelHeader
          title="Project Intelligence Assistant"
          subtitle="Ask grounded questions about schedules, progress records, evidence, vision analysis, and delays."
          actions={
            selectedProject && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={handleNewConversation}
                disabled={creatingConversation || sending}
              >
                {creatingConversation ? 'Creating...' : '+ New Chat'}
              </Button>
            )
          }
        />
        <PanelBody>
          {loadingProjects ? (
            <p className="assistant-muted">Loading projects...</p>
          ) : projects.length === 0 ? (
            <div className="assistant-empty">
              <p>Create a project first to query schedules, progress, and delay insights.</p>
              <Link to="/app/projects" className="btn btn-primary ui-btn--sm">
                Go to Projects
              </Link>
            </div>
          ) : (
            <div className="assistant-controls">
              <SelectInput
                label="Project"
                value={selectedProjectId}
                onChange={(event) => setSelectedProjectId(event.target.value)}
              >
                {projects.map((proj) => (
                  <option key={proj.id} value={String(proj.id)}>
                    {proj.name}
                  </option>
                ))}
              </SelectInput>
              <SelectInput
                label="Activity Scope"
                value={selectedActivityId}
                onChange={(event) => setSelectedActivityId(event.target.value)}
              >
                <option value="">All Project Activities</option>
                {activities.map((act) => (
                  <option key={act.id} value={String(act.id)}>
                    {act.name}
                  </option>
                ))}
              </SelectInput>
            </div>
          )}

          {error && (
            <div className="assistant-error" role="alert">
              <span>{error}</span>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => selectedProjectId && loadProjectContext(selectedProjectId)}
              >
                Retry
              </Button>
            </div>
          )}
        </PanelBody>
      </Panel>

      {selectedProject && (
        <div className="assistant-shell">
          <Panel className="assistant-history-panel">
            <PanelHeader
              title="Conversations"
              subtitle={`${conversations.length} saved`}
            />
            <PanelBody>
              {loadingConversations ? (
                <p className="assistant-muted">Loading conversations...</p>
              ) : conversations.length === 0 ? (
                <p className="assistant-muted">
                  No conversations for {selectedProject.name} yet. Ask a question or start a new chat.
                </p>
              ) : (
                <div className="assistant-conv-list" role="list">
                  {conversations.map((conv) => {
                    const isActive = Number(conv.id) === Number(activeConversationId);
                    return (
                      <button
                        key={conv.id}
                        type="button"
                        role="listitem"
                        className={`assistant-conv-item ${
                          isActive ? 'assistant-conv-item--active' : ''
                        }`}
                        onClick={() => handleSelectConversation(conv.id)}
                      >
                        <span className="assistant-conv-item__title">{conv.title}</span>
                        <span className="assistant-conv-item__meta mono">
                          {formatTimestamp(conv.updated_at)}
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
            </PanelBody>
          </Panel>

          <Panel className="assistant-chat-panel">
            <PanelHeader
              title={activeConversation ? activeConversation.title : selectedProject.name}
              subtitle="Grounded strictly in indexed project records"
              actions={<Badge tone="blueprint">RAG + Gemini</Badge>}
            />
            <PanelBody className="assistant-chat-body">
              <div className="assistant-messages" aria-live="polite">
                {loadingThread ? (
                  <p className="assistant-muted">Loading conversation history...</p>
                ) : messages.length === 0 ? (
                  <div className="assistant-starter">
                    <p className="assistant-muted">
                      Ask about schedule adherence, site evidence verification, AI inspection findings, or delay assessments for <strong>{selectedProject.name}</strong>.
                    </p>
                    <div className="assistant-prompts">
                      {SAMPLE_QUESTIONS.map((q) => (
                        <button
                          key={q}
                          type="button"
                          className="assistant-prompt-chip"
                          disabled={sending}
                          onClick={() => handleSendQuestion(null, q)}
                        >
                          {q}
                        </button>
                      ))}
                    </div>
                  </div>
                ) : (
                  messages.map((msg) => {
                    const isUser = msg.sender_role === 'user';
                    const refs = Array.isArray(msg.supporting_records)
                      ? msg.supporting_records
                      : [];
                    const missing = Array.isArray(msg.missing_information)
                      ? msg.missing_information
                      : [];

                    return (
                      <article
                        key={msg.id}
                        className={`assistant-msg ${
                          isUser ? 'assistant-msg--user' : 'assistant-msg--assistant'
                        }`}
                      >
                        <div className="assistant-msg__head">
                          <span className="mono assistant-msg__role">
                            {isUser ? 'Manager' : 'SiteSightAI'}
                          </span>
                          <span className="mono assistant-msg__time">
                            {formatTimestamp(msg.created_at)}
                          </span>
                        </div>

                        <p className="assistant-msg__content">{msg.content}</p>

                        {!isUser && missing.length > 0 && (
                          <div className="assistant-msg__gaps">
                            <span className="mono assistant-msg__sublabel">
                              Missing Information
                            </span>
                            <ul>
                              {missing.map((item, idx) => (
                                <li key={`${msg.id}-gap-${idx}`}>{item}</li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {!isUser && refs.length > 0 && (
                          <div className="assistant-msg__refs">
                            <span className="mono assistant-msg__sublabel">
                              Supporting Project Records ({refs.length})
                            </span>
                            <div className="assistant-ref-chips">
                              {refs.map((ref) => {
                                const key = `${msg.id}-${ref.source_type}-${ref.source_id}`;
                                const label = `${formatLabel(ref.source_type)} #${ref.source_id}`;
                                const matchPct =
                                  typeof ref.similarity === 'number'
                                    ? ` · ${Math.round(ref.similarity * 100)}%`
                                    : '';

                                if (ref.source_type === 'evidence') {
                                  return (
                                    <button
                                      key={key}
                                      type="button"
                                      className="assistant-ref-chip"
                                      onClick={() => setInspectEvidenceId(ref.source_id)}
                                    >
                                      {label}
                                      {matchPct} · Inspect
                                    </button>
                                  );
                                }

                                return (
                                  <Link
                                    key={key}
                                    to={getRecordTargetRoute(ref)}
                                    className="assistant-ref-chip"
                                  >
                                    {label}
                                    {matchPct}
                                  </Link>
                                );
                              })}
                            </div>
                          </div>
                        )}
                      </article>
                    );
                  })
                )}

                {sending && (
                  <div className="assistant-msg assistant-msg--assistant assistant-msg--loading">
                    <span className="mono assistant-msg__role">SiteSightAI</span>
                    <p className="assistant-muted">
                      Retrieving project records and generating grounded answer...
                    </p>
                  </div>
                )}
                <div ref={threadEndRef} />
              </div>

              <form className="assistant-composer" onSubmit={handleSendQuestion}>
                <textarea
                  className="assistant-composer__input"
                  rows={2}
                  maxLength={2000}
                  placeholder={`Ask about ${selectedProject.name} schedules, progress, evidence, or delays...`}
                  value={draftMessage}
                  onChange={(event) => setDraftMessage(event.target.value)}
                  onKeyDown={handleComposerKeyDown}
                  disabled={sending}
                  aria-label="Project intelligence question"
                />
                <div className="assistant-composer__footer">
                  <span className="mono assistant-composer__hint">
                    Project-scoped · Grounded citations
                  </span>
                  <Button
                    type="submit"
                    variant="primary"
                    size="sm"
                    disabled={sending || !draftMessage.trim()}
                  >
                    {sending ? 'Sending...' : 'Ask'}
                  </Button>
                </div>
              </form>
            </PanelBody>
          </Panel>
        </div>
      )}

      <EvidenceInspectModal
        open={Boolean(inspectEvidenceId)}
        onClose={() => setInspectEvidenceId(null)}
        projectId={selectedProjectId}
        evidenceId={inspectEvidenceId}
      />
    </div>
  );
}
