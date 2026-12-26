BEGIN TRANSACTION;
CREATE TABLE comparison_diffs (
	id INTEGER NOT NULL,
	comparison_id VARCHAR(36) NOT NULL,
	asset_tag VARCHAR(128) NOT NULL,
	change_type VARCHAR(16) NOT NULL,
	field VARCHAR(64),
	before_value JSON,
	after_value JSON,
	PRIMARY KEY (id),
	FOREIGN KEY(comparison_id) REFERENCES comparison_runs (id) ON DELETE CASCADE
);
INSERT INTO "comparison_diffs" VALUES(1,'0ff064fb-b26e-4d87-9dd8-e62f2bb4d07b','MTR-001','changed','power_kw',15,18.5);
CREATE TABLE comparison_runs (
	id VARCHAR(36) NOT NULL,
	before_filename VARCHAR(255) NOT NULL,
	after_filename VARCHAR(255) NOT NULL,
	created_at DATETIME NOT NULL,
	added_count INTEGER NOT NULL,
	removed_count INTEGER NOT NULL,
	changed_count INTEGER NOT NULL,
	unchanged_count INTEGER NOT NULL,
	added JSON NOT NULL,
	removed JSON NOT NULL,
	changed JSON NOT NULL,
	PRIMARY KEY (id)
);
INSERT INTO "comparison_runs" VALUES('0ff064fb-b26e-4d87-9dd8-e62f2bb4d07b','before.csv','after.csv','2026-12-26 13:30:56.139451',0,0,1,1,'[]','[]','[{"asset_tag": "MTR-001", "changes": [{"field": "power_kw", "before": 15, "after": 18.5}]}]');
CREATE TABLE validation_issues (
	id INTEGER NOT NULL,
	validation_id VARCHAR(36) NOT NULL,
	severity VARCHAR(10) NOT NULL,
	rule VARCHAR(64) NOT NULL,
	row_number INTEGER,
	asset_tag TEXT,
	field TEXT,
	message TEXT NOT NULL,
	suggestion TEXT,
	PRIMARY KEY (id),
	FOREIGN KEY(validation_id) REFERENCES validation_runs (id) ON DELETE CASCADE
);
INSERT INTO "validation_issues" VALUES(1,'2d947f6b-68f7-4e90-9e70-e8ae3348e38e','warning','UNKNOWN_PANEL_REFERENCE',3,'MTR-001','panel_tag','Panel ''PNL-B'' is not present in this register.',NULL);
CREATE TABLE validation_runs (
	id VARCHAR(36) NOT NULL,
	filename VARCHAR(255) NOT NULL,
	created_at DATETIME NOT NULL,
	quality_score FLOAT NOT NULL,
	total_rows INTEGER NOT NULL,
	valid_rows INTEGER NOT NULL,
	issue_count INTEGER NOT NULL,
	returned_issue_count INTEGER NOT NULL,
	issues_truncated BOOLEAN NOT NULL,
	error_count INTEGER NOT NULL,
	warning_count INTEGER NOT NULL,
	info_count INTEGER NOT NULL,
	records JSON NOT NULL,
	source_columns JSON NOT NULL,
	PRIMARY KEY (id)
);
INSERT INTO "validation_runs" VALUES('2d947f6b-68f7-4e90-9e70-e8ae3348e38e','register.csv','2026-12-26 13:30:56.095251',85.0,2,2,1,1,0,0,1,0,'[{"asset_tag": "PNL-A", "asset_name": "Main Panel", "asset_type": "panel", "location": "Plant 1", "panel_tag": null, "circuit_ref": null, "voltage_v": 400, "power_kw": 0, "status": "active"}, {"asset_tag": "MTR-001", "asset_name": "Motor", "asset_type": "motor", "location": "Plant 1", "panel_tag": "PNL-B", "circuit_ref": "C-01", "voltage_v": 400, "power_kw": 15, "status": "active"}]','["asset_tag", "asset_name", "asset_type", "location", "panel_tag", "circuit_ref", "voltage_v", "power_kw", "status"]');
CREATE INDEX ix_validation_runs_created_at ON validation_runs (created_at);
CREATE INDEX ix_comparison_runs_created_at ON comparison_runs (created_at);
CREATE INDEX ix_validation_issues_validation_id ON validation_issues (validation_id);
CREATE INDEX ix_validation_issues_rule ON validation_issues (rule);
CREATE INDEX ix_validation_issues_severity ON validation_issues (severity);
CREATE INDEX ix_comparison_diffs_asset_tag ON comparison_diffs (asset_tag);
CREATE INDEX ix_comparison_diffs_change_type ON comparison_diffs (change_type);
CREATE INDEX ix_comparison_diffs_comparison_id ON comparison_diffs (comparison_id);
COMMIT;
