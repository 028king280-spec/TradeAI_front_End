# Add verify_operator_authorization to Master AI Mutation Endpoints

- **Proposal ID**: PROP-MASTER-AI-AUTH-GUARD
- **Finding ID**: ISSUE-MASTER-AI-ROUTE-AUTH
- **Engine**: MASTER_AI
- **Root Cause**: POST /api/master-ai/toggle and /learn lack verify_operator_authorization dependency.
- **Suggested Change**: Add Depends(verify_operator_authorization) to state-changing Master AI routes.
- **Rollback Procedure**: Remove Depends(verify_operator_authorization) if needed.
- **Approval Required**: YES
