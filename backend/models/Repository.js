const mongoose = require('mongoose');

const RepositorySchema = new mongoose.Schema({
  repoId: { type: String, required: true, unique: true },
  userId: { type: mongoose.Schema.Types.ObjectId, ref: 'User', required: true },
  repoUrl: { type: String, required: true },
  owner: { type: String, required: true },
  name: { type: String, required: true },
  ref: { type: String },
  status: { type: String, enum: ['INDEXING', 'READY', 'FAILED'], default: 'INDEXING' },
  indexedAt: { type: Date },
  // When the current indexing attempt started; used to detect orphaned INDEXING records
  indexingStartedAt: { type: Date },
  errorMessage: { type: String },
  chunkCount: { type: Number },
  fileCount: { type: Number },
  // Live progress reported by the engine while INDEXING
  progress: {
    phase: String,
    done: Number,
    total: Number,
    message: String,
    elapsedS: Number,
    etaS: Number,
    updatedAt: Date,
  },
  // Summary of the last successful run (mode, files added/changed/removed, redactions, parsers, model)
  indexStats: { type: mongoose.Schema.Types.Mixed },
  createdAt: { type: Date, default: Date.now },
});

RepositorySchema.index({ userId: 1, createdAt: -1 });

module.exports = mongoose.model('Repository', RepositorySchema);
