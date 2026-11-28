const mongoose = require('mongoose');

const RepositorySchema = new mongoose.Schema({
  repoId: {
    type: String,
    required: true,
    unique: true
  },
  userId: {
    type: mongoose.Schema.Types.ObjectId,
    ref: 'User',
    required: true
  },
  repoUrl: {
    type: String,
    required: true
  },
  owner: {
    type: String,
    required: true
  },
  name: {
    type: String,
    required: true
  },
  status: {
    type: String,
    enum: ['INDEXING', 'READY', 'FAILED'],
    default: 'INDEXING'
  },
  indexedAt: {
    type: Date
  },
  // When the current indexing attempt started; used to detect orphaned INDEXING records
  indexingStartedAt: {
    type: Date
  },
  errorMessage: {
    type: String
  },
  chunkCount: {
    type: Number
  },
  createdAt: {
    type: Date,
    default: Date.now
  }
});

module.exports = mongoose.model('Repository', RepositorySchema);