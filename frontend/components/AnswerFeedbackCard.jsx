import React from 'react';

// End-of-session feedback for one answer, from its background LLM
// evaluation. Shown on the summary and the detailed report, never during
// the interview.
const AnswerFeedbackCard = ({ evaluation = {} }) => {
  const { status } = evaluation;
  const offTopic = evaluation.off_topic || evaluation.relevance <= 1;
  return (
    <div className="answer-feedback-card">
      <p className="answer-feedback-title">Answer feedback <span className="muted">(AI estimate)</span></p>
      {(status === 'pending' || !status) && <p className="muted">Evaluating...</p>}
      {status === 'skipped' && <p className="muted">No answer was detected for this question.</p>}
      {status === 'failed' && <p className="muted">Not available</p>}
      {status === 'ok' && (
        <>
          <span className={`badge ${offTopic ? 'badge--danger' : 'badge--success'}`}>
            {offTopic ? 'Off topic' : `Relevant ${evaluation.relevance}/5`}
          </span>
          {evaluation.feedback && <p>{evaluation.feedback}</p>}
          {evaluation.strengths?.length > 0 && <p><strong>Strengths:</strong> {evaluation.strengths.join('; ')}</p>}
          {evaluation.gaps?.length > 0 && <p><strong>Gaps:</strong> {evaluation.gaps.join('; ')}</p>}
          {evaluation.key_points_missed?.length > 0 && (
            <p><strong>A strong answer would also mention:</strong> {evaluation.key_points_missed.join('; ')}</p>
          )}
        </>
      )}
    </div>
  );
};

export default AnswerFeedbackCard;
