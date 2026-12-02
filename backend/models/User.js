const mongoose = require('mongoose');
const { hashPassword, verifyPassword } = require('../lib/auth');

const UserSchema = new mongoose.Schema({
  username: { type: String, required: true, unique: true, trim: true, minlength: 3 },
  passwordHash: { type: String, required: true },
  salt: { type: String, required: true },
  // 'scrypt' for new/rehashed accounts; absent = legacy PBKDF2 (1000 iterations), upgraded on next login
  hashAlgo: { type: String },
  createdAt: { type: Date, default: Date.now },
});

UserSchema.methods.setPassword = function setPassword(password) {
  Object.assign(this, hashPassword(password));
};

// Returns { ok, needsRehash }; comparison is constant-time.
UserSchema.methods.validatePassword = function validatePassword(password) {
  return verifyPassword(this, password);
};

module.exports = mongoose.model('User', UserSchema);
