"""Initial private coding schema (frozen DDL; no application-model imports)."""
from alembic import op

revision = "001_core"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.execute('CREATE TABLE coding_problems (\n\ttitle VARCHAR(255) NOT NULL, \n\tsource VARCHAR(64) NOT NULL, \n\tsource_url VARCHAR(512), \n\tstatement TEXT NOT NULL, \n\tconstraints TEXT, \n\tinput_format TEXT, \n\toutput_format TEXT, \n\talgorithm_category VARCHAR(64) NOT NULL, \n\tdifficulty VARCHAR(32) NOT NULL, \n\ttime_limit_ms INTEGER NOT NULL, \n\tmemory_limit_mb INTEGER NOT NULL, \n\tis_benchmark BOOLEAN NOT NULL, \n\tbenchmark_split VARCHAR(32), \n\tmetadata_json JSONB, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id)\n)')
    op.execute('CREATE INDEX ix_coding_problems_category ON coding_problems (algorithm_category)')
    op.execute('CREATE INDEX ix_coding_problems_difficulty ON coding_problems (difficulty)')
    op.execute('CREATE INDEX ix_coding_problems_id ON coding_problems (id)')
    op.execute('CREATE INDEX ix_coding_problems_is_benchmark ON coding_problems (is_benchmark)')
    op.execute('CREATE TABLE coding_test_cases (\n\tproblem_id UUID NOT NULL, \n\tinput_data TEXT NOT NULL, \n\texpected_output TEXT NOT NULL, \n\tis_sample BOOLEAN NOT NULL, \n\tis_hidden BOOLEAN NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(problem_id) REFERENCES coding_problems (id) ON DELETE CASCADE\n)')
    op.execute('CREATE INDEX ix_coding_test_cases_id ON coding_test_cases (id)')
    op.execute('CREATE INDEX ix_coding_test_cases_problem_id ON coding_test_cases (problem_id)')
    op.execute('CREATE TABLE coding_submissions (\n\tproblem_id UUID, \n\tlanguage VARCHAR(32) NOT NULL, \n\trouting_mode VARCHAR(32) NOT NULL, \n\ttarget_model VARCHAR(128), \n\tmax_attempts INTEGER NOT NULL, \n\tcost_budget_usd FLOAT, \n\tlatency_budget_ms INTEGER, \n\tstatus VARCHAR(32) NOT NULL, \n\tfinal_solution_code TEXT, \n\tinitial_model VARCHAR(128), \n\tfinal_model VARCHAR(128), \n\ttotal_attempts INTEGER NOT NULL, \n\tpassed_test_cases INTEGER NOT NULL, \n\ttotal_test_cases INTEGER NOT NULL, \n\ttotal_cost_usd FLOAT NOT NULL, \n\ttotal_latency_ms INTEGER NOT NULL, \n\ttrace_json JSONB, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(problem_id) REFERENCES coding_problems (id) ON DELETE SET NULL\n)')
    op.execute('CREATE INDEX ix_coding_submissions_created_at ON coding_submissions (created_at)')
    op.execute('CREATE INDEX ix_coding_submissions_id ON coding_submissions (id)')
    op.execute('CREATE INDEX ix_coding_submissions_problem_id ON coding_submissions (problem_id)')
    op.execute('CREATE INDEX ix_coding_submissions_status ON coding_submissions (status)')
    op.execute('CREATE TABLE coding_attempts (\n\tsubmission_id UUID NOT NULL, \n\tattempt_number INTEGER NOT NULL, \n\tmodel_id VARCHAR(128) NOT NULL, \n\tprovider_name VARCHAR(64) NOT NULL, \n\trouting_reason TEXT, \n\tgenerated_code TEXT, \n\talgorithm_explanation TEXT, \n\tcomplexity_estimate VARCHAR(128), \n\texecution_status VARCHAR(64) NOT NULL, \n\tpassed_tests INTEGER NOT NULL, \n\ttotal_tests INTEGER NOT NULL, \n\tcompiler_output TEXT, \n\truntime_stdout TEXT, \n\truntime_stderr TEXT, \n\terror_message TEXT, \n\tfailed_cases_json JSONB, \n\tprompt_tokens INTEGER NOT NULL, \n\tcompletion_tokens INTEGER NOT NULL, \n\ttotal_tokens INTEGER NOT NULL, \n\tcost_usd FLOAT NOT NULL, \n\tlatency_ms INTEGER NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(submission_id) REFERENCES coding_submissions (id) ON DELETE CASCADE\n)')
    op.execute('CREATE INDEX ix_coding_attempts_id ON coding_attempts (id)')
    op.execute('CREATE INDEX ix_coding_attempts_model_id ON coding_attempts (model_id)')
    op.execute('CREATE INDEX ix_coding_attempts_status ON coding_attempts (execution_status)')
    op.execute('CREATE INDEX ix_coding_attempts_submission_id ON coding_attempts (submission_id)')
    op.execute('CREATE TABLE coding_model_profiles (\n\tmodel_id VARCHAR(128) NOT NULL, \n\tprovider_name VARCHAR(64) NOT NULL, \n\tdisplay_name VARCHAR(128) NOT NULL, \n\toverall_pass_rate FLOAT NOT NULL, \n\tfirst_attempt_pass_rate FLOAT NOT NULL, \n\tcompilation_failure_rate FLOAT NOT NULL, \n\truntime_failure_rate FLOAT NOT NULL, \n\tarrays_strings_pass_rate FLOAT NOT NULL, \n\tdynamic_programming_pass_rate FLOAT NOT NULL, \n\tgraphs_pass_rate FLOAT NOT NULL, \n\ttrees_data_structures_pass_rate FLOAT NOT NULL, \n\tgreedy_binary_search_pass_rate FLOAT NOT NULL, \n\tdebugging_repair_pass_rate FLOAT NOT NULL, \n\teasy_pass_rate FLOAT NOT NULL, \n\tmedium_pass_rate FLOAT NOT NULL, \n\thard_pass_rate FLOAT NOT NULL, \n\tavg_latency_ms FLOAT NOT NULL, \n\tavg_cost_per_attempt FLOAT NOT NULL, \n\tinput_cost_per_1k FLOAT NOT NULL, \n\toutput_cost_per_1k FLOAT NOT NULL, \n\tsample_count INTEGER NOT NULL, \n\tlast_evaluated_at TIMESTAMP WITH TIME ZONE, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tUNIQUE (model_id)\n)')
    op.execute('CREATE INDEX ix_coding_model_profiles_id ON coding_model_profiles (id)')
    op.execute('CREATE INDEX ix_coding_model_profiles_model_id ON coding_model_profiles (model_id)')

def downgrade():
    op.drop_table('coding_model_profiles')
    op.drop_table('coding_attempts')
    op.drop_table('coding_submissions')
    op.drop_table('coding_test_cases')
    op.drop_table('coding_problems')
