const mongoose = require('mongoose');

const CitationSchema = new mongoose.Schema({
  index: Number,
  marker: String,
  file_path: String,
  file_name: String,
  start_line: Number,
  end_line: Number,
  symbol_name: String,
  symbol_type: String,
  language: String,
  raw_code_content: String,
  cited: Boolean,
}, { _id: false });

const MessageSchema = new mongoose.Schema({
  role: { type: String, enum: ['user', 'assistant'], required: true },
  content: { type: String, required: true },
  citations: [CitationSchema],
  // Backend-side grounding check of the answer (see engine/answer/citations.py)
  validation: {
    cited: [Number],
    invalid_markers: [String],
    unverified_paths: [String],
    abstained: Boolean,
    uncited: Boolean,
  },
  provider: { model: String, fallback: Boolean },
  createdAt: { type: Date, default: Date.now },
});

const ChatSessionSchema = new mongoose.Schema({
  sessionId: { type: String, required: true, unique: true },
  userId: { type: mongoose.Schema.Types.ObjectId, ref: 'User', required: true },
  repoId: { type: String, required: true },
  title: { type: String, required: true, default: 'New Chat Session' },
  messages: [MessageSchema],
  createdAt: { type: Date, default: Date.now },
});

ChatSessionSchema.index({ userId: 1, repoId: 1, createdAt: -1 });

module.exports = mongoose.model('ChatSession', ChatSessionSchema);
